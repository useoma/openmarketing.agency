"""Exercise directory delivery through native approval, the publisher task, and background recovery."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from datetime import UTC, datetime, timedelta
import json
import re
from threading import Barrier, BrokenBarrierError

import pytest

from hermes_cli.config import atomic_config_replace, atomic_config_write
from hermes_cli import kanban_db
from hermes_cli.kanban_db_connect import connect_closing
from hermes_cli.kanban_db_dispatch import dispatch_once
from hermes_cli.oma_campaigns import connection_state, directory_ledger, directory_listings, publication_tasks, publications
from hermes_cli.oma_campaigns.directory_provider import DirectoryProviderError
from hermes_cli.oma_campaigns.source import read_mapping
from hermes_cli.oma_workspace.channel_actions import ChannelActions
from tests.oma_campaign_fixtures import bundle

AUTHOR = "demo__worker"
PUBLISHER = "demo__publisher"
PRODUCT = "https://www.demo.example/"
MAILBOX = "listings@demo.example"
DRAFT = {
    "kind": "directory-listing", "platform": "toolfound-mcp", "account": {"id": MAILBOX},
    "content": {"title": "Demo", "text": "Approved software listing."},
    "target": {"id": "demo.example", "url": PRODUCT},
    # Read once at import: a release time this fresh means "submit as soon as approved".
    "scheduled_at": publications._now(),
}


class FixtureProvider:
    def __init__(self):
        self.receipt = {"status": "missing"}
        self.submissions = []
        self.verifications = []
        self.fail_send = False
        self.mail_received = False

    def mailbox(self, address, account_id=None):
        assert address == MAILBOX
        assert account_id in {None, "ca-pinned"}
        return "ca-pinned"

    def status(self, url, submission_id=None):
        assert url == PRODUCT
        assert submission_id in {None, "submission-1"}
        return self.receipt

    def submit(self, url, email, name, description):
        self.submissions.append((url, email, name, description))
        if self.fail_send:
            raise DirectoryProviderError("Transport outcome is unknown.", may_have_written=True)
        self.receipt = {"status": "awaiting_email", "submission_id": "submission-1"}
        return self.receipt

    def verify_from_inbox(self, account_id, address, url, started_at, provider_id):
        self.verifications.append((account_id, address, url, started_at, provider_id))
        if self.mail_received:
            self.receipt = {"status": "queued", "submission_id": "submission-1"}
        return self.mail_received


@pytest.fixture
def directory_campaign(bundle):
    home, source, cli = bundle
    path = source / "campaigns/demo/config.yaml"
    atomic_config_write(path, {**read_mapping(path), "model": "provider/test-model", "mode": "approve"})
    brand = source / "brand"
    brand.mkdir()
    atomic_config_write(brand / "config.yaml", {"id": "demo", "name": "Demo", "description": "A software product",
                                                "website": {"status": "verified", "url": PRODUCT}})
    assert cli(["install", "demo"]) == 0
    assert cli(["lifecycle", "demo", "resumed"]) == 0
    binding = {"source": "composio", "integrations": ["toolfound-mcp", "gmail"]}
    config = {**read_mapping(path), "integrations": binding["integrations"], "integration_connections": {"composio": binding}}
    atomic_config_write(path, {**config, connection_state.APPLIED: connection_state.route_digest(config)})
    return home, path


def _prepare(home, payload=DRAFT):
    draft = publications.save_publication(home, "demo", AUTHOR, payload)
    publication_id = draft["id"]
    assert draft["status"] == "pending_approval"
    with pytest.raises(ValueError, match="must be approved|delivered through the browser"):
        directory_listings.start_submission(home, "demo", PUBLISHER, publication_id, 1, provider=FixtureProvider())
    approved = publications.approve_publication(home, "demo", publication_id, 1, "operator",
                                                schedule_version=draft["schedule_version"])
    with connect_closing(board="campaign-demo") as conn:
        # The publisher ends each card after its delivery; one card per profile runs at a time.
        for card in kanban_db.list_tasks(conn, status="running", assignee=PUBLISHER):
            assert kanban_db.complete_task(conn, card.id, summary="Done.", expected_run_id=card.current_run_id)
        result = dispatch_once(conn, board="campaign-demo", spawn_fn=lambda *_, **__: None)
        assert [task for task, assignee, *_ in result.spawned if assignee == PUBLISHER] == [approved["task_id"]]
    return publication_id


def _tick(home, provider, now):
    [attempt] = directory_ledger.due(home, now)
    directory_listings.reconcile_attempt(home, attempt, provider=provider, now=now)


def test_approved_listing_verifies_email_and_only_finishes_after_launch(directory_campaign):
    home, _ = directory_campaign
    publication_id = _prepare(home)
    provider = FixtureProvider()
    with pytest.raises(ValueError, match="assigned publication command"):
        publications.claim_publication(home, "demo", PUBLISHER, publication_id, 1)
    start = directory_listings.start_submission(home, "demo", PUBLISHER, publication_id, 1, provider=provider, now=100)
    assert start["state"] == "prepared"
    assert not {"claim_token", "connected_account_id", "mailbox"} & start.keys()
    assert not provider.submissions
    _tick(home, provider, 100)
    assert provider.submissions == [(PRODUCT, MAILBOX, "Demo", "Approved software listing.")]
    _tick(home, provider, 120)
    assert provider.verifications == [("ca-pinned", MAILBOX, PRODUCT, 100, "submission-1")]
    provider.mail_received = True
    _tick(home, provider, 165)
    provider.receipt["launch_date"] = "1970-07-01"
    _tick(home, provider, 210)
    queued = directory_listings.submission_status(home, "demo", publication_id)
    assert queued["state"] == "queued" and queued["next_check_at"] == 210 + 7 * 86400
    assert publications.get_publication(home, "demo", PUBLISHER, publication_id)["status"] == "publishing"
    [preview] = publications.list_publications(home, "demo")["publications"]
    assert preview["directory_state"] == "queued"
    provider.receipt = {"status": "live", "submission_id": "submission-1", "listing_url": "https://toolfound.com/tool/demo"}
    _tick(home, provider, 181 * 86400)
    live = publications.get_publication(home, "demo", PUBLISHER, publication_id)
    assert live["status"] == "published"
    assert live["result"]["url"] == provider.receipt["listing_url"]
    assert directory_ledger.get(home, publication_id)["claim_token"] is None


def test_lost_submission_response_never_sends_again(directory_campaign):
    home, _ = directory_campaign
    publication_id = _prepare(home)
    provider = FixtureProvider()
    provider.fail_send = True
    directory_listings.start_submission(home, "demo", PUBLISHER, publication_id, 1, provider=provider, now=100)
    with pytest.raises(DirectoryProviderError):
        _tick(home, provider, 100)
    _tick(home, provider, 280)
    _tick(home, provider, 580)
    assert len(provider.submissions) == 1
    assert directory_listings.submission_status(home, "demo", publication_id)["state"] == "unknown"
    _tick(home, provider, 3700)
    assert directory_listings.submission_status(home, "demo", publication_id)["detail"] == "submission-outcome-uncertain"
    assert publications.get_publication(home, "demo", PUBLISHER, publication_id)["status"] == "failed"


def test_a_queued_listing_the_directory_no_longer_has_ends_after_a_day(directory_campaign):
    from hermes_cli.oma_campaigns import directory_existing, history

    home, _ = directory_campaign
    publication_id = _prepare(home)
    provider = FixtureProvider()
    provider.mail_received = True
    directory_listings.start_submission(home, "demo", PUBLISHER, publication_id, 1, provider=provider, now=100)
    # Still in the directory's queue after 90 days: OMA keeps waiting.
    for now in (100, 120, 165, 90 * 86400):
        _tick(home, provider, now)

    def waiting():
        return publications.get_publication(home, "demo", PUBLISHER, publication_id)["status"] == "publishing"

    assert waiting() and directory_listings.submission_status(home, "demo", publication_id)["state"] == "queued"

    # One odd answer, then the queue again; then a check that failed in between. Neither ends it, nor counts later.
    queued, gone, start = provider.receipt, {"status": "missing"}, 100 * 86400
    for now, receipt in ((start, gone), (start + 3600, queued), (start + 86400, gone)):
        provider.receipt = receipt
        _tick(home, provider, now)
    directory_listings.note_failed_check(home, publication_id)
    start += 86400 + 3600
    for now in range(start, start + 86400, 3600):
        _tick(home, provider, now)
        assert waiting()

    # A whole day of the same answer: the listing is gone, and the owner reads why.
    _tick(home, provider, start + 86400)
    failed = publications.get_publication(home, "demo", PUBLISHER, publication_id)
    assert failed["status"] == "failed" and failed["result"]["next_step"] == "manual"
    assert "Toolfound no longer has this submission" in failed["result"]["error"]
    [event] = [row for row in history.campaign_history(home)["items"] if row["event"] == "failed"]
    assert event["reason"] == failed["result"]["error"]
    assert directory_ledger.due(home, 200 * 86400) == []

    # It went out once, and it still counts as sent: neither this copy nor another draft goes there again.
    assert len(provider.submissions) == 1
    assert "toolfound-mcp" in directory_existing.submitted(home, "demo", "demo.example")
    another = _prepare(home)
    with pytest.raises(ValueError, match="It is not sent twice"):
        directory_listings.start_submission(home, "demo", PUBLISHER, another, 1, provider=provider, now=start + 86400)
    assert len(provider.submissions) == 1


def test_an_article_sent_to_an_editor_waits_on_after_its_mail_left_the_sent_folder(directory_campaign):
    """FeedMyStartup's check only finds OMA's own mail in Gmail: deleting it takes nothing off the editor's desk."""
    home, _ = directory_campaign
    article = json.dumps({"article": "Teams review product configuration in one place. " * 120,
                          "images": ["https://www.demo.example/a.png", "https://www.demo.example/b.png"]})
    publication_id = _prepare(home, {**DRAFT, "platform": "feedmystartup",
                                    "content": {"title": "Demo", "text": article}})

    class Provider(FixtureProvider):
        def status(self, url, submission_id=None, **_):
            return self.receipt

        def submit(self, url, email, name, description, *, account_id):
            self.submissions.append(url)
            self.receipt = {"status": "queued", "submission_id": "sent-mail"}
            return self.receipt

    provider = Provider()
    directory_listings.start_submission(home, "demo", PUBLISHER, publication_id, 1, provider=provider, now=100)
    _tick(home, provider, 100)
    provider.receipt = {"status": "missing"}
    for day in range(2, 9):
        _tick(home, provider, day * 86400)
    assert directory_listings.submission_status(home, "demo", publication_id)["state"] == "queued"
    assert publications.get_publication(home, "demo", PUBLISHER, publication_id)["status"] == "publishing"
    assert provider.submissions == [PRODUCT]


def test_existing_listing_is_not_attributed_to_the_current_revision(directory_campaign):
    home, _ = directory_campaign
    publication_id = _prepare(home)
    provider = FixtureProvider()
    provider.receipt = {"status": "live", "submission_id": "submission-1", "listing_url": "https://toolfound.com/tool/demo"}
    directory_listings.start_submission(home, "demo", PUBLISHER, publication_id, 1, provider=provider, now=100)
    _tick(home, provider, 100)
    assert not provider.submissions and not provider.verifications
    status = directory_listings.submission_status(home, "demo", publication_id)
    assert status["detail"] == "existing-provider-record"
    assert status["listing_url"] == "https://toolfound.com/tool/demo"
    publication = publications.get_publication(home, "demo", PUBLISHER, publication_id)
    assert publication["status"] == "failed"
    assert publication["result"] == {
        "error": "Already listed on Toolfound: https://toolfound.com/tool/demo. "
                 "OMA skipped this directory and did not submit again.",
        "next_step": "already_listed",
    }


def test_existing_listing_without_a_link_is_still_skipped(directory_campaign):
    home, _ = directory_campaign
    publication_id = _prepare(home)
    provider = FixtureProvider()
    provider.receipt = {"status": "existing"}
    directory_listings.start_submission(home, "demo", PUBLISHER, publication_id, 1, provider=provider, now=100)
    _tick(home, provider, 100)
    assert not provider.submissions
    result = publications.get_publication(home, "demo", PUBLISHER, publication_id)["result"]
    assert result["next_step"] == "already_listed" and result["error"].startswith("Already listed on Toolfound.")


def test_disconnect_after_reservation_prevents_delivery(directory_campaign):
    home, path = directory_campaign
    publication_id = _prepare(home)
    provider = FixtureProvider()
    directory_listings.start_submission(home, "demo", PUBLISHER, publication_id, 1, provider=provider, now=100)
    config = read_mapping(path)
    atomic_config_replace(path, {**config, "integration_connections": {"toolfound-mcp": None, "gmail": None}})
    with pytest.raises(ValueError, match="Connect and sync"):
        _tick(home, provider, 100)
    assert not provider.submissions


def test_a_direct_route_without_gmail_goes_through_the_browser_before_the_owner_approves(directory_campaign):
    """The play accepts an IMAP inbox, but a direct route works only with Gmail through Composio. The writer hears it
    at save, with the ID that sends the same directory through the browser, not the owner after their approval."""
    from hermes_cli.oma_campaigns.directory_routes import DIRECTORY_ROUTES
    from hermes_cli.oma_campaigns.directory_web import web_directory
    from hermes_cli.oma_campaigns.launch_catalog import is_launch

    home, path = directory_campaign
    routes = [route for route in DIRECTORY_ROUTES if not is_launch(route)]
    connected = read_mapping(path)
    atomic_config_replace(path, {**connected, "mode": "yolo",
                                 "integration_connections": {"toolfound-mcp": None, "gmail": None}})
    with pytest.raises(publications.PublicationError, match="platform curlship-com"):
        publications.save_publication(home, "demo", AUTHOR, {
            **DRAFT, "platform": "curlship", "content": {"title": "Demo", "text": '{"tagline":"Approved tagline"}'}})
    assert publications.save_publication(home, "demo", AUTHOR, {**DRAFT, "platform": "curlship-com"})["status"] == "approved"
    # A directory with terms to accept waits for a person on this route too.
    terms = publications.save_publication(home, "demo", AUTHOR, {**DRAFT, "platform": "shapelessai-com"})
    assert terms["status"] == "pending_approval" and terms["directory_terms_url"].startswith("https://shapelessai.com/")
    # Each route's message names a way that works: a browser ID, or leaving the directory out.
    for route in routes:
        assert directory_listings.route_problem(connected, route) is None
        problem = directory_listings.route_problem(read_mapping(path), route)
        browser = re.search(r"with platform ([a-z0-9-]+):", problem)
        assert web_directory(browser[1]) if browser else f"directory-existing skip {route} --reason not_a_fit" in problem


def test_a_record_under_either_name_of_a_directory_stops_a_second_draft(directory_campaign):
    from hermes_cli.oma_campaigns import directory_existing

    home, _ = directory_campaign
    copy = {"title": "Demo", "text": '{"tagline":"Approved tagline"}'}
    directory_existing.record(home, "demo", "curlship", listed=True, url="https://curlship.com/l/7")
    with pytest.raises(publications.PublicationError, match="already listed on CurlShip"):
        publications.save_publication(home, "demo", AUTHOR, {**DRAFT, "platform": "curlship-com"})
    directory_existing.record(home, "demo", "curlship", listed=False)
    directory_existing.skip(home, "demo", "curlship-com", "paid")
    with pytest.raises(publications.PublicationError, match="OMA skips CurlShip"):
        publications.save_publication(home, "demo", AUTHOR, {**DRAFT, "platform": "curlship", "content": copy})


def test_listing_requires_domain_mailbox_and_exact_host(directory_campaign):
    home, _ = directory_campaign
    with pytest.raises(ValueError, match="inbox on the product domain"):
        publications.save_publication(home, "demo", AUTHOR, {**DRAFT, "account": {"id": "maker@gmail.com"}})
    with pytest.raises(ValueError, match="target ID"):
        publications.save_publication(home, "demo", AUTHOR, {**DRAFT, "target": {**DRAFT["target"], "id": "other.example"}})


def test_azn8_uses_connected_gmail_and_publishes_only_after_verification(directory_campaign):
    home, path = directory_campaign
    config = {**read_mapping(path), "integrations": ["gmail"],
              "integration_connections": {"composio": {"source": "composio", "integrations": ["gmail"]}}}
    atomic_config_replace(path, {**config, connection_state.APPLIED: connection_state.route_digest(config)})
    mailbox = "maker@gmail.com"
    publication_id = _prepare(home, {**DRAFT, "platform": "azn8", "account": {"id": mailbox},
                                    "content": {"title": "Demo", "text": '{"tagline":"Approved tagline","description":"Product copy"}'}})

    class Provider:
        ready = False
        published = False

        def mailbox(self, address, account_id=None):
            assert address == mailbox and account_id in {None, "ca-pinned"}
            return "ca-pinned"

        def status(self, url, submission_id=None, **kwargs):
            assert url == PRODUCT
            return {"status": "missing"}

        def submit(self, url, email, name, description, *, tagline):
            assert (url, email, name, description, tagline) == (PRODUCT, mailbox, "Demo", "Product copy", "Approved tagline")
            return {"status": "awaiting_email"}

        def verify_from_inbox(self, account_id, address, url, started_at, submission_id=None):
            assert (account_id, address, url, started_at, submission_id) == ("ca-pinned", mailbox, PRODUCT, 100, None)
            return self.ready

        def publish(self, url, email, name, description, *, tagline):
            assert self.ready and not self.published
            assert (url, email, name, description, tagline) == (PRODUCT, mailbox, "Demo", "Product copy", "Approved tagline")
            self.published = True
            return {"status": "live", "submission_id": "demo", "listing_url": "https://azn8.com/listing/demo"}

    provider = Provider()
    directory_listings.start_submission(home, "demo", PUBLISHER, publication_id, 1, provider=provider, now=100)
    _tick(home, provider, 100)
    _tick(home, provider, 120)
    assert not provider.published
    provider.ready = True
    _tick(home, provider, 165)
    assert directory_listings.submission_status(home, "demo", publication_id)["state"] == "ready-to-publish"
    _tick(home, provider, 165)
    live = publications.get_publication(home, "demo", PUBLISHER, publication_id)
    assert provider.published and live["result"]["url"] == "https://azn8.com/listing/demo"



def test_a_directory_account_omas_password_cannot_open_is_answered_in_approvals(directory_campaign, tmp_path,
                                                                                monkeypatch):
    home, path = directory_campaign
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    monkeypatch.setenv("OMA_CONNECTOR_PRIVATE_DIR", str(private))
    config = {**read_mapping(path), "integrations": ["gmail"],
              "integration_connections": {"composio": {"source": "composio", "integrations": ["gmail"]}}}
    atomic_config_replace(path, {**config, connection_state.APPLIED: connection_state.route_digest(config)})
    mailbox = "maker@gmail.com"
    publication_id = _prepare(home, {**DRAFT, "platform": "azn8", "account": {"id": mailbox},
                                    "content": {"title": "Demo", "text": '{"tagline":"Approved tagline","description":"Copy"}'}})

    class Provider(FixtureProvider):
        def mailbox(self, address, account_id=None):
            return "ca-pinned"

        def status(self, url, submission_id=None, **kwargs):
            return {"status": "missing"}

        def submit(self, url, email, name, description, *, tagline):
            raise DirectoryProviderError("AZN8 already has an account for maker@gmail.com, and OMA doesn't know its "
                                         "password.", needs_action=True, next_step="account_password")

    provider = Provider()
    directory_listings.start_submission(home, "demo", PUBLISHER, publication_id, 1, provider=provider, now=100)
    _tick(home, provider, 100)
    waiting = publications.get_publication(home, "demo", PUBLISHER, publication_id)
    assert waiting["status"] == "failed" and waiting["result"]["next_step"] == "account_password"
    asked = publications.listing_account(home, "demo", publication_id)
    assert asked["needs_password"] and asked["account"] is None

    with pytest.raises(publications.PublicationError, match="Enter the password, or choose a reset"):
        publications.answer_account(home, "demo", publication_id, 1, "operator", "pw", reset=True)
    reopened = publications.answer_account(home, "demo", publication_id, 1, "operator", "Their-Password-1")
    assert reopened["revision"] == 2 and reopened["status"] == "approved"
    shown = publications.listing_account(home, "demo", publication_id)["account"]
    assert (shown["password"], shown["origin"]) == ("Their-Password-1", "you")
    # The blocked attempt is released, so the reopened revision is reserved and sent again.
    assert directory_ledger.get(home, publication_id) is None
    with pytest.raises(publications.PublicationError, match="not waiting for an account password"):
        publications.answer_account(home, "demo", publication_id, 2, "operator", reset=True)

    from hermes_cli.oma_workspace.server import WorkspaceError, campaign_listing_account
    root = home / "oma"
    assert campaign_listing_account(root, "demo", publication_id)["account"]["password"] == "Their-Password-1"
    for request in ({"revision": 2, "approver": "operator"}, {"revision": 2, "approver": "operator", "password": "x",
                                                              "reset": True}, {"revision": 2, "approver": "o", "extra": 1}):
        with pytest.raises(WorkspaceError, match="Enter the password, or choose a reset"):
            campaign_listing_account(root, "demo", publication_id, request)
    with pytest.raises(WorkspaceError, match="not waiting for an account password"):
        campaign_listing_account(root, "demo", publication_id, {"revision": 2, "approver": "operator", "reset": True})

def test_another_directory_delivers_through_its_badge_route(directory_campaign):
    home, _ = directory_campaign
    exact = json.dumps({
        "tagline": "Product configuration review for software teams",
        "summary": "Track product configuration updates and review each change with the team. " * 2,
        "what_it_does": "A workspace tracks product settings and records every revision for review. " * 5,
        "who_its_for": "Software teams use it to review configuration and keep a record of approved changes. " * 2,
        "highlights": ["Review configuration", "Record each revision", "Share approvals"],
        "pricing_model": "freemium", "category": "forms-surveys", "tags": ["software", "review"],
    })
    publication_id = _prepare(home, {**DRAFT, "platform": "another-directory", "content": {"title": "Demo", "text": exact}})

    class Provider(FixtureProvider):
        def status(self, url, submission_id=None, *, email, name, description):
            assert (url, email, name, description) == (PRODUCT, MAILBOX, "Demo", exact)
            return {"status": "missing"}

        def submit(self, url, email, name, description):
            assert (url, email, name, description) == (PRODUCT, MAILBOX, "Demo", exact)
            return {"status": "live", "submission_id": "demo", "listing_url": "https://another.directory/tools/demo"}

    provider = Provider()
    directory_listings.start_submission(home, "demo", PUBLISHER, publication_id, 1, provider=provider, now=100)
    _tick(home, provider, 100)
    live = publications.get_publication(home, "demo", PUBLISHER, publication_id)
    assert live["result"]["url"] == "https://another.directory/tools/demo"
    assert not provider.verifications



def test_a_sent_badge_listing_waits_for_the_directorys_badge_check(directory_campaign):
    """IndieLineup-style free listings go live when the directory finds the badge, up to 21 days after the form."""
    home, _ = directory_campaign
    exact = json.dumps({
        "tagline": "Product configuration review for software teams",
        "summary": "Track product configuration updates and review each change with the team. " * 2,
        "what_it_does": "A workspace tracks product settings and records every revision for review. " * 5,
        "who_its_for": "Software teams use it to review configuration and keep a record of approved changes. " * 2,
        "highlights": ["Review configuration", "Record each revision", "Share approvals"],
        "pricing_model": "freemium", "category": "forms-surveys", "tags": ["software", "review"],
    })
    publication_id = _prepare(home, {**DRAFT, "platform": "another-directory", "content": {"title": "Demo", "text": exact}})

    class Provider(FixtureProvider):
        def status(self, url, submission_id=None, **_):
            return self.receipt

        def submit(self, url, email, name, description):
            self.submissions.append(url)
            raise DirectoryProviderError("The sent form has no confirmed live listing yet.", may_have_written=True)

    provider = Provider()
    directory_listings.start_submission(home, "demo", PUBLISHER, publication_id, 1, provider=provider, now=100)
    with pytest.raises(DirectoryProviderError):
        _tick(home, provider, 100)
    _tick(home, provider, 280)
    for now in (3700, 2 * 86400, 20 * 86400):
        _tick(home, provider, now)
        state = directory_listings.submission_status(home, "demo", publication_id)
        assert (state["state"], state["detail"]) == ("unknown", "awaiting-directory-badge-check")
        assert publications.get_publication(home, "demo", PUBLISHER, publication_id)["status"] == "publishing"
    assert directory_listings.submission_status(home, "demo", publication_id)["next_check_at"] == 21 * 86400
    [preview] = publications.list_publications(home, "demo")["publications"]
    assert preview["directory_detail"] == "awaiting-directory-badge-check"
    assert preview["directory_sent_at"] == "1970-01-01T00:01:40+00:00"
    assert preview["directory_next_check_at"] == "1970-01-22T00:00:00+00:00"
    directory_listings.note_failed_check(home, publication_id)
    directory_listings.note_failed_check(home, publication_id)
    assert directory_listings.submission_status(home, "demo", publication_id)["detail"] == "check-failed-2"
    assert provider.submissions == [PRODUCT]
    _tick(home, provider, 22 * 86400)
    failed = publications.get_publication(home, "demo", PUBLISHER, publication_id)
    assert failed["status"] == "failed" and failed["result"]["next_step"] == "manual"

def test_nowfound_confirms_from_the_connected_inbox_and_reconciles_live(directory_campaign):
    home, _ = directory_campaign
    payload = {**DRAFT, "platform": "nowfound", "content": {
        "title": "Demo", "text": '{"tagline":"Configuration reviews for software teams"}',
    }}
    publication_id = _prepare(home, payload)

    class Provider(FixtureProvider):
        def status(self, url, submission_id=None, *, email):
            assert email == MAILBOX and url == PRODUCT
            return self.receipt

        def submit(self, url, email, name, description, *, tagline):
            assert (url, email, name, description, tagline) == (
                PRODUCT, MAILBOX, "Demo", "", "Configuration reviews for software teams",
            )
            self.receipt = {"status": "awaiting_email", "submission_id": "demo"}
            return self.receipt

        def verify_from_inbox(self, account_id, address, url, started_at, provider_id):
            self.verifications.append((account_id, address, url, started_at, provider_id))
            return self.mail_received

    provider = Provider()
    directory_listings.start_submission(home, "demo", PUBLISHER, publication_id, 1, provider=provider, now=100)
    _tick(home, provider, 100)
    assert directory_listings.submission_status(home, "demo", publication_id)["state"] == "awaiting-verification"
    _tick(home, provider, 120)
    assert provider.verifications == [("ca-pinned", MAILBOX, PRODUCT, 100, "demo")]
    provider.mail_received = True
    _tick(home, provider, 165)
    assert directory_listings.submission_status(home, "demo", publication_id)["state"] == "verifying"
    provider.receipt = {"status": "live", "submission_id": "demo", "listing_url": "https://nowfound.app/launch/demo"}
    _tick(home, provider, 700)
    assert publications.get_publication(home, "demo", PUBLISHER, publication_id)["result"]["url"] == provider.receipt["listing_url"]


def test_catalog_directory_without_a_route_is_delivered_by_the_publisher_browser(directory_campaign):
    home, _ = directory_campaign
    payload = {**DRAFT, "platform": "dodopayments-com",
               "content": {"title": "Demo", "text": "Approved software listing for the directory form."}}
    publication_id = _prepare(home, payload)
    draft = publications.get_publication(home, "demo", PUBLISHER, publication_id)
    with connect_closing(board="campaign-demo") as conn:
        body = conn.execute("SELECT body FROM tasks WHERE id = ?", (draft["task_id"],)).fetchone()[0]
    assert "directory-account <directory-id> <email>" in body and "directory-inbox" in body
    assert "directory-submit" not in body
    with pytest.raises(ValueError, match="delivered through the browser"):
        directory_listings.start_submission(home, "demo", PUBLISHER, publication_id, 1, provider=FixtureProvider())
    claim = publications.claim_publication(home, "demo", PUBLISHER, publication_id, 1)
    done = publications.finish_publication(home, "demo", PUBLISHER, publication_id, 1, claim["claim_token"], {
        "provider_id": "dodopayments-com:demo", "url": "https://index.dodopayments.com/tools/demo"})
    assert done["status"] == "published"


def _browser_listing_needs(home, platform, questions):
    payload = {**DRAFT, "platform": platform,
               "content": {"title": "Demo", "text": "Approved software listing for the directory form."}}
    publication_id = _prepare(home, payload)
    claim = publications.claim_publication(home, "demo", PUBLISHER, publication_id, 1)
    result = {"error": f"{platform} needs more brand details.", "next_step": "needs_input"}
    return publications.finish_publication(home, "demo", PUBLISHER, publication_id, 1, claim["claim_token"],
                                           {**result, "questions": questions} if questions else result)


def test_missing_form_details_are_asked_once_and_requeue_every_listing_they_unblock(directory_campaign):
    home, _ = directory_campaign
    founded, city = "Founding date (month and year)", "Company city and country"
    with pytest.raises(publications.PublicationError, match="needs_input with a questions list"):
        _browser_listing_needs(home, "dodopayments-com", None)
    first = _browser_listing_needs(home, "tracxn-com", [founded])
    second = _browser_listing_needs(home, "feedough-com", [founded, city])
    assert first["status"] == "approved" and first["result"]["questions"] == [founded]
    assert "publications facts" in _task_body(first) and "needs_input" in _task_body(first)
    with pytest.raises(publications.PublicationError, match="Answer every question"):
        publications.answer_publication(home, "demo", first["id"], 1, "operator", {founded: " "})
    answered = publications.answer_publication(home, "demo", first["id"], 1, "operator", {founded: "March 2026"})
    assert answered["status"] == "approved" and answered["revision"] == 2 and answered["result"] is None
    assert answered["task_id"] and answered["task_id"] != first["task_id"]
    assert answered["content"] == first["content"] and answered["approval"]["by"] == "operator"
    assert publications.listing_facts(home, "demo") == {founded: "March 2026"}
    # The city is still unknown, so the second listing keeps waiting for its own answer.
    assert publications.get_publication(home, "demo", PUBLISHER, second["id"])["status"] == "approved"
    with pytest.raises(publications.PublicationError, match="not waiting"):
        publications.answer_publication(home, "demo", first["id"], 2, "operator", {founded: "x"})
    from hermes_cli.oma_workspace.server import WorkspaceError, campaign_publications

    answers = {founded: "April 2026", city: "Kathmandu, Nepal"}
    with pytest.raises(WorkspaceError, match="Invalid publication update"):
        campaign_publications(home / "oma", "demo", publication_id=second["id"], operation="answer",
                              request={"revision": 1, "answers": answers})
    reopened = campaign_publications(home / "oma", "demo", publication_id=second["id"], operation="answer",
                                     request={"revision": 1, "approver": "operator", "answers": answers})
    assert reopened["status"] == "approved" and reopened["task_id"]
    assert publications.listing_facts(home, "demo") == {founded: "April 2026", city: "Kathmandu, Nepal"}



def test_the_publisher_fills_what_it_can_work_out_and_its_answers_requeue_waiting_listings(directory_campaign):
    home, _ = directory_campaign
    competitors, address = "Three main competitors", "Company street address"
    waiting = _browser_listing_needs(home, "tracxn-com", [competitors])
    still = _browser_listing_needs(home, "feedough-com", [competitors, address])
    body = _task_body(waiting)
    # Written fields, competitors and dates are filled, not asked; engagement the venue requires is done.
    assert "about the maker" in body and "search the web for products that solve the same problem" in body
    assert "facts --save" in body and "never act on the brand's own listing" in body
    assert "next_step` `site_broken`" in body
    # A plain question in the page text is answered; only a CAPTCHA widget or picture puzzle goes to a person.
    assert "\"What is 2+3?\"" in body and "is a form field, not a CAPTCHA" in body
    with pytest.raises(publications.PublicationError, match="Save 1 to"):
        publications.remember_facts(home, "demo", {competitors: " "})
    saved = publications.remember_facts(home, "demo", {competitors: "Availity, Cohere Health, Infinitus"})
    assert saved["queued"] == [waiting["id"]]
    reopened = publications.get_publication(home, "demo", PUBLISHER, waiting["id"])
    assert reopened["status"] == "approved" and reopened["revision"] == 2
    assert reopened["approval"]["by"] == waiting["approval"]["by"]
    assert publications.get_publication(home, "demo", PUBLISHER, still["id"])["status"] == "approved"
    assert publications.listing_facts(home, "demo") == {competitors: "Availity, Cohere Health, Infinitus"}


def test_a_directory_whose_own_form_fails_is_skipped_without_asking(directory_campaign):
    home, _ = directory_campaign
    payload = {**DRAFT, "platform": "aivalley-ai",
               "content": {"title": "Demo", "text": "Approved software listing for the directory form."}}
    publication_id = _prepare(home, payload)
    claim = publications.claim_publication(home, "demo", PUBLISHER, publication_id, 1)
    publications.finish_publication(home, "demo", PUBLISHER, publication_id, 1, claim["claim_token"], {
        "error": "AI Valley's form fails to send mail on every try", "next_step": "site_broken"})
    from hermes_cli.oma_campaigns import directory_existing

    assert directory_existing.skipped(home, "demo", "aivalley-ai")["skipped"] == "broken"
    with pytest.raises(publications.PublicationError, match="OMA skips"):
        publications.save_publication(home, "demo", AUTHOR, payload)


def test_captcha_directories_are_tried_first_and_wait_for_the_end_only_after_failing(directory_campaign):
    from hermes_cli.oma_campaigns import directory_existing

    home, _ = directory_campaign
    # By default a CAPTCHA the publisher can't clear goes to a person in the live tab; this campaign chose to wait.
    assert publications.captcha_directories(home, "demo") == "ask"
    publications.set_captcha_directories(home, "demo", "skip")
    assert publications.captcha_directories(home, "demo") == "skip"
    # The catalog says OpenAlternative shows a Turnstile: it is still drafted, since the publisher clears CAPTCHAs.
    checked = {row["directory"]: row for row in directory_existing.check(home, "demo", ["openalternative-co"])}
    assert checked["openalternative-co"].get("skipped") is None
    # The task tells the publisher to clear the CAPTCHA itself; only a form it could not clear is left for later.
    payload = {**DRAFT, "platform": "tracxn-com",
               "content": {"title": "Demo", "text": "Approved software listing for the directory form."}}
    publication_id = _prepare(home, payload)
    body = _task_body(publications.get_publication(home, "demo", PUBLISHER, publication_id))
    assert "`captcha_only`" in body and "person-step" not in body and "2+3" in body
    assert "never solve" not in body and "browser_vision" in body and "CAPSOLVER" not in body
    assert body.index("new Camofox tab") < body.index("`captcha_only`")
    assert "person-step" in publication_tasks._task_body("a" * 32, 1, web_listing=True)
    # Directory listings and launch boards both work in Camofox, with the same CAPTCHA steps.
    for card in (publication_tasks._web_listing_body("a" * 32, 1), publication_tasks._web_launch_body("a" * 32, 1, "peerlist")):
        assert publication_tasks.CAMOFOX_BROWSER_GUIDANCE in card and "browser_vision" in card and "CAPSOLVER" not in card
        assert "click its checkbox in Camofox" in card
        # OMA's own solver comes right after waiting, before clicking or reading the puzzle by hand.
        solver = card.index("hermes_cli.oma_campaigns captcha solve --url")
        assert card.index("wait 5-10 seconds") < solver < card.index("click its checkbox in Camofox")
        assert "submit the form right away" in card
        # Clearing it is part of the job: a fresh tab and a later second round come before any person or skip.
        assert "not a reason to stop" in card and "new Camofox tab" in card
        assert card.index("Retrying the CAPTCHA on") < card.index("Only when the second round fails")
        # Neither a cookie bar over the check nor a check that asks later is a refusal: no step of the round is spent on it.
        assert "when it is `covered`, close what lies over the check" in card
        assert "when it is `not_shown`, nothing was refused" in card
        # A box that never loads for OMA is no reason to look for it round after round (index.dodopayments.com).
        assert "still shows no box, go to the fallback at once" in card
        # Terms that ban bots are no reason to stop either: neither a skip nor a question to the owner.
        assert publication_tasks.VENUE_TERMS_GUIDANCE in card
    claim = publications.claim_publication(home, "demo", PUBLISHER, publication_id, 1)
    publications.finish_publication(home, "demo", PUBLISHER, publication_id, 1, claim["claim_token"], {
        "error": "Tracxn needs a person for its CAPTCHA: reCAPTCHA", "next_step": "captcha_only"})
    assert directory_existing.skipped(home, "demo", "tracxn-com")["skipped"] == "captcha"

    # The person says yes at the end: the directory can be listed again and the stopped listing is queued.
    with pytest.raises(publications.PublicationError, match="skip or ask"):
        publications.set_captcha_directories(home, "demo", "solve")
    opted = publications.set_captcha_directories(home, "demo", "ask")
    assert set(opted["cleared"]) == {"tracxn-com"} and opted["queued"] == [publication_id]
    assert publications.captcha_directories(home, "demo") == "ask"
    again = publications.get_publication(home, "demo", PUBLISHER, publication_id)
    assert again["status"] == "approved" and again["revision"] == 2
    body = _task_body(again)
    assert "person-step" in body and "`captcha_only`" not in body
    assert directory_existing.check(home, "demo", ["openalternative-co"])[0].get("skipped") is None


def test_a_saas_page_listing_leaves_the_key_to_oma(directory_campaign):
    _home, _ = directory_campaign
    body = publication_tasks._task_body("a" * 32, 1, directory_listing=True, listing_platform="saas-page")
    assert "creates the key" in body and "launch-saas-page-key" not in body and "directory-submit" in body
    other = publication_tasks._task_body("a" * 32, 1, directory_listing=True, listing_platform="curlship")
    assert "SaaS Page" not in other

def _task_body(publication):
    with connect_closing(board="campaign-demo") as conn:
        return conn.execute("SELECT body FROM tasks WHERE id = ?", (publication["task_id"],)).fetchone()[0]


def test_directory_list_gives_each_listing_one_stage_a_plan_can_count(directory_campaign):
    """The play's queue counts listings by stage, so each publication state maps to exactly one stage."""
    from hermes_cli.oma_campaigns import launches

    home, _ = directory_campaign
    browser = {**DRAFT, "content": {"title": "Demo", "text": "Approved software listing for the directory form."}}
    waiting = publications.save_publication(home, "demo", AUTHOR, {**browser, "platform": "dodopayments-com"})
    sent = _prepare(home, {**browser, "platform": "tracxn-com"})
    claim = publications.claim_publication(home, "demo", PUBLISHER, sent, 1)
    publications.finish_publication(home, "demo", PUBLISHER, sent, 1, claim["claim_token"], {
        "provider_id": "tracxn-com:demo", "url": "https://tracxn.com/d/demo"})
    asking = _browser_listing_needs(home, "feedough-com", ["Company city and country"])
    paid = _prepare(home, {**browser, "platform": "aivalley-ai"})
    claim = publications.claim_publication(home, "demo", PUBLISHER, paid, 1)
    publications.finish_publication(home, "demo", PUBLISHER, paid, 1, claim["claim_token"], {
        "error": "Paid listing only on AI Valley: $49", "next_step": "paid_only"})
    routed = _prepare(home)
    provider = FixtureProvider()
    directory_listings.start_submission(home, "demo", PUBLISHER, routed, 1, provider=provider, now=100)
    _tick(home, provider, 100)
    # Approved for the moment a directory's free slots reopen: the card waits for its time and keeps its place.
    later = publications.save_publication(home, "demo", AUTHOR, {
        **browser, "platform": "showmebest-ai", "scheduled_at": "2099-01-01T00:05:00+00:00"})
    publications.approve_publication(home, "demo", later["id"], 1, "operator", schedule_version=later["schedule_version"])

    records = {record["directory"]: record for record in launches.campaign_listings(home, "demo")}
    assert {key: record["stage"] for key, record in records.items()} == {
        "dodopayments-com": "waiting_approval", "tracxn-com": "submitted", "feedough-com": "parked",
        "aivalley-ai": "skipped", "toolfound-mcp": "confirming", "showmebest-ai": "scheduled"}
    assert records["showmebest-ai"]["scheduled_at"].startswith("2099-01-01")
    assert records["dodopayments-com"]["publication_id"] == waiting["id"]
    assert records["dodopayments-com"]["name"] == "Index by Dodo Payments"
    assert records["dodopayments-com"]["domain_rating"] == 83
    assert records["tracxn-com"]["listing_url"] == "https://tracxn.com/d/demo"
    assert records["feedough-com"]["next_step"] == "needs_input" and asking["id"] == records["feedough-com"]["publication_id"]
    assert records["aivalley-ai"]["error"].startswith("Paid listing only")
    assert records["toolfound-mcp"]["ledger_state"] == "awaiting-verification"
    assert all(record["created_at"] for record in records.values())


@pytest.mark.parametrize("platform", ["not-in-catalog", "f6s-com"])
def test_unknown_or_excluded_directories_cannot_be_drafted(directory_campaign, platform):
    home, _ = directory_campaign
    with pytest.raises(ValueError, match="directory-add"):
        publications.save_publication(home, "demo", AUTHOR, {**DRAFT, "platform": platform})


@pytest.mark.parametrize("url, expected", [("https://www.futuretools.io/", "futuretools-io"),
                                           ("https://newtools.site/", "newtools-site")])
def test_any_directory_can_be_added_and_then_listed_through_the_browser(directory_campaign, url, expected):
    from hermes_cli.oma_campaigns import directory_catalog, directory_web

    home, _ = directory_campaign
    with pytest.raises(ValueError, match="public https"):
        directory_catalog.add_directory("http://newtools.site/")
    # futuretools-io is on the catalog's excluded list; adding it is a deliberate choice to list there.
    entry = directory_catalog.add_directory(url, submission_url=url + "submit", notes="Free listing; needs an account")
    assert entry["id"] == expected and entry["added"] is True and entry["submission_url"] == url + "submit"
    assert directory_web.web_directory(expected)["name"] == entry["name"]
    assert directory_catalog.add_directory(url)["id"] == expected  # adding again keeps one entry
    payload = {**DRAFT, "platform": expected,
               "content": {"title": "Demo", "text": "Approved software listing for the directory form."}}
    publication_id = _prepare(home, payload)
    body = _task_body(publications.get_publication(home, "demo", PUBLISHER, publication_id))
    assert "directory-account <directory-id> <email>" in body
    # A catalog directory is never shadowed by an addition.
    assert directory_catalog.add_directory("https://dodopayments.com/")["niche"] != "Added by a campaign"


def test_shapeless_terms_are_reviewed_even_in_yolo_mode(directory_campaign):
    home, path = directory_campaign
    atomic_config_write(path, {**read_mapping(path), "mode": "yolo"})
    payload = {**DRAFT, "platform": "shapeless-directory", "content": {
        "title": "Demo", "text": json.dumps({
            "tagline": "Configuration reviews for software teams",
            "description": "Demo records and reviews configuration changes before each software release. " * 2,
            "categories": ["developer-tools"], "pricing": "freemium",
        }),
    }}
    saved = publications.save_publication(home, "demo", AUTHOR, payload)
    assert saved["status"] == "pending_approval"
    assert saved["task_id"] is None
    assert saved["directory_terms_url"] == "https://shapelessai.com/ai-tools/terms"
    approved = publications.approve_publication(home, "demo", saved["id"], 1, "operator",
                                                schedule_version=saved["schedule_version"])
    assert approved["approval"]["source"] == "human" and approved["task_id"]


def test_long_directory_review_links_to_the_full_approval(directory_campaign):
    home, _ = directory_campaign
    draft = {**DRAFT, "content": {**DRAFT["content"], "text": DRAFT["content"]["text"] * 40}}
    publication_id = publications.save_publication(home, "demo", AUTHOR, draft)["id"]

    message = ChannelActions(home).approval(
        ("telegram", "owner"), ["review", f"demo/{publication_id}"], "https://console.example",
    )

    assert f"https://console.example/approvals/demo/{publication_id}" in message
    assert "/approval confirm" not in message


def _claimed_browser_listing(home, platform="tracxn-com"):
    payload = {**DRAFT, "platform": platform,
               "content": {"title": "Demo", "text": "Approved software listing for the directory form."}}
    publication_id = _prepare(home, payload)
    return publication_id, publications.claim_publication(home, "demo", PUBLISHER, publication_id, 1)["claim_token"]


def test_a_persons_step_on_a_closed_card_is_no_longer_shown(directory_campaign):
    home, _ = directory_campaign
    publication_id, token = _claimed_browser_listing(home)
    publications.ask_person(home, "demo", PUBLISHER, publication_id, 1, token, "https://tracxn.com/sign-in",
                            "Solve the CAPTCHA on Tracxn's sign-in", wait=0)

    def listed():
        page = publications.list_publications(home, "demo", id=publication_id)
        return page["publications"][0]

    assert listed()["person_step"]["url"] == "https://tracxn.com/sign-in"
    assert publications.active_person_step(home, "demo", publication_id)
    # The listing was redrafted and its card closed: nothing is left for the person to do.
    with connect_closing(board="campaign-demo") as conn:
        [card] = kanban_db.list_tasks(conn, status="running", assignee=PUBLISHER)
        assert kanban_db.complete_task(conn, card.id, summary="Replaced by a new draft.",
                                       expected_run_id=card.current_run_id)
    assert "person_step" not in listed()
    assert publications.active_person_step(home, "demo", publication_id) is None


def test_a_browser_listing_cut_off_mid_delivery_is_taken_over_by_its_cards_next_run(directory_campaign):
    home, _ = directory_campaign
    publication_id, token = _claimed_browser_listing(home)
    # The run that claimed it died (a restart, a crash); the dispatcher gives the card a new run.
    with connect_closing(board="campaign-demo") as conn:
        [card] = kanban_db.list_tasks(conn, status="running", assignee=PUBLISHER)
        assert kanban_db.reclaim_task(conn, card.id, reason="worker exited", signal_fn=lambda *_: None)
        result = dispatch_once(conn, board="campaign-demo", spawn_fn=lambda *_, **__: None)
        assert card.id in [task for task, assignee, *_ in result.spawned if assignee == PUBLISHER]
    again = publications.claim_publication(home, "demo", PUBLISHER, publication_id, 1)
    assert again["claim_token"] == token and again["status"] == "publishing"
    finished = publications.finish_publication(home, "demo", PUBLISHER, publication_id, 1, token,
                                               {"provider_id": "tracxn-com:demo", "url": "https://tracxn.com/d/demo"})
    assert finished["status"] == "published"


def test_a_listing_is_only_sent_until_a_check_finds_it_live(directory_campaign):
    """A browser listing is recorded as soon as its form went out, here to the directory's preview page while it reviews
    the listing, so every view says it was sent. A route records a listing only once the directory shows it: live."""
    from hermes_cli.oma_campaigns import history

    home, _ = directory_campaign
    sent, token = _claimed_browser_listing(home, "verifiedtools-info")
    publications.finish_publication(home, "demo", PUBLISHER, sent, 1, token, {
        "provider_id": "verifiedtools-info:demo", "url": "https://www.verifiedtools.info/preview/demo"})
    routed = _prepare(home)
    provider = FixtureProvider()
    directory_listings.start_submission(home, "demo", PUBLISHER, routed, 1, provider=provider, now=100)
    _tick(home, provider, 100)
    provider.mail_received = True
    _tick(home, provider, 120)
    _tick(home, provider, 165)
    assert directory_listings.submission_status(home, "demo", routed)["state"] == "queued"

    def views():
        return {item["id"]: item for item in publications.list_publications(home, "demo")["publications"]}

    # Queued in the directory's review: not out yet, so it has no listing state.
    assert views()[routed]["status"] == "publishing" and "listing_state" not in views()[routed]
    provider.receipt = {"status": "live", "submission_id": "submission-1", "listing_url": "https://toolfound.com/tool/demo"}
    _tick(home, provider, 165 + 3600)

    listed = views()
    assert (listed[sent]["status"], listed[sent]["listing_state"]) == ("published", "sent")
    assert listed[sent]["result"]["url"] == "https://www.verifiedtools.info/preview/demo"
    assert (listed[routed]["status"], listed[routed]["listing_state"]) == ("published", "live")
    assert listed[routed]["result"]["url"] == "https://toolfound.com/tool/demo"
    now = datetime.now(UTC)
    calendar = {item["id"]: item for item in publications.calendar_publications(
        home, (now - timedelta(days=1)).isoformat(), (now + timedelta(days=1)).isoformat())["publications"]}
    assert (calendar[sent]["listing_state"], calendar[routed]["listing_state"]) == ("sent", "live")
    posted = {row["publication"]["id"]: row["publication"] for row in history.campaign_history(home)["items"]
              if row["event"] == "posted"}
    assert (posted[sent]["listing_state"], posted[routed]["listing_state"]) == ("sent", "live")
    assert posted[sent]["url"] == "https://www.verifiedtools.info/preview/demo"


def test_the_weekly_link_check_decides_whether_a_browser_listing_is_live(directory_campaign, tmp_path, monkeypatch, capsys):
    """No route follows a listing that went out through a directory's own form, so nothing but the weekly check can say
    the directory published it. Runs the check's own program on the campaign's own list, as the orchestrator does."""
    import subprocess
    import sys
    from pathlib import Path

    from hermes_cli.oma_campaigns import history, launches
    from hermes_cli.oma_campaigns.__main__ import main

    home, _ = directory_campaign
    preview, page = "https://www.verifiedtools.info/preview/demo", "https://www.verifiedtools.info/tools/demo"
    sent, token = _claimed_browser_listing(home, "verifiedtools-info")
    publications.finish_publication(home, "demo", PUBLISHER, sent, 1, token, {
        "provider_id": "verifiedtools-info:demo", "url": preview})
    now = datetime.now(UTC)
    program = Path(__file__).parents[2] / "oma-bundle/skills/functions/listing-desk/scripts/linkcheck.py"
    listings, links, pages = tmp_path / "LISTINGS.json", tmp_path / "LINKS.json", tmp_path / "pages"
    pages.mkdir()

    def shown():
        """State and link of the listing in every view the Console reads, and its stage and link in directory-list."""
        [row] = publications.list_publications(home, "demo", id=sent)["publications"]
        [day] = publications.calendar_publications(home, (now - timedelta(days=1)).isoformat(),
                                                   (now + timedelta(days=1)).isoformat())["publications"]
        [posted] = [item["publication"] for item in history.campaign_history(home)["items"] if item["event"] == "posted"]
        [record] = launches.campaign_listings(home, "demo")
        found = row["listing_state"], row["result"]["url"]
        assert found == (day["listing_state"], day["url"]) == (posted["listing_state"], posted["url"])
        return row["listing_state"], record["stage"], record["listing_url"], row["result"]["url"]

    def command(*args):
        with monkeypatch.context() as patch:
            patch.setenv("HERMES_HOME", str(home / "profiles" / AUTHOR))
            code = main(["directory-existing", "live", *args])
        return code, capsys.readouterr()

    def weekly_check(html=None):
        listings.write_text(json.dumps({"listings": launches.campaign_listings(home, "demo")}), encoding="utf-8")
        if html is not None:
            (pages / "verifiedtools-info.html").write_text(html, encoding="utf-8")
        run = subprocess.run([sys.executable, "-I", str(program), "--product", PRODUCT, "--listings", str(listings),
                              "--html", str(pages)], capture_output=True, text=True, check=True)
        links.write_text(run.stdout, encoding="utf-8")
        code, out = command("--links", str(links))
        assert code == 0, out.err
        return json.loads(out.out)

    in_review = ("sent", "submitted", preview, preview)
    assert shown() == in_review
    # Still in the directory's review: its page doesn't link to the product yet.
    assert weekly_check("<p>Demo is waiting for review.</p>") == {"live": [], "no_longer_live": []}
    assert shown() == in_review
    # Published: every view says so.
    linking = f'<a href="{PRODUCT}">Demo</a>'
    assert weekly_check(linking) == {"live": ["Verified Tools"], "no_longer_live": []}
    assert shown() == ("live", "live", preview, preview)
    # A page the check can't read says nothing about the listing.
    assert weekly_check("<title>Just a moment...</title> cf-challenge") == {"live": [], "no_longer_live": []}
    assert shown()[0] == "live"
    # The link is gone, so the listing no longer counts as live.
    assert weekly_check("<p>Nothing here</p>") == {"live": [], "no_longer_live": ["Verified Tools"]}
    assert shown() == in_review

    # The form answered with a preview page, and the listing went live on another one: every view links that page, and
    # the next weekly check reads it.
    assert command("verifiedtools-info", "--url", page)[0] == 0
    assert shown() == ("live", "live", page, page)
    assert weekly_check(linking) == {"live": ["Verified Tools"], "no_longer_live": []}
    assert json.loads(links.read_text(encoding="utf-8"))["results"][0]["url"] == page
    # Recording the listing again keeps what is known about it; a directory without the product has none.
    from hermes_cli.oma_campaigns import directory_existing
    directory_existing.record(home, "demo", "verifiedtools-info", listed=True)
    assert shown() == ("live", "live", page, page)
    assert command("tracxn-com", "--url", "https://tracxn.com/d/demo")[0] != 0
    links.write_text('["not the check\'s output"]', encoding="utf-8")
    assert command("--links", str(links))[0] != 0
    assert shown()[0] == "live"


def test_a_browser_listings_claim_is_released_when_its_run_is_gone_and_its_card_is_open(directory_campaign):
    from hermes_cli.oma_campaigns import publication_retry

    home, _ = directory_campaign
    publication_id, _token = _claimed_browser_listing(home)
    assert publication_retry.recover_orphaned_claims(home, "demo") == {"failed": [], "released": []}
    with connect_closing(board="campaign-demo") as conn:
        [card] = kanban_db.list_tasks(conn, status="running", assignee=PUBLISHER)
        assert kanban_db.reclaim_task(conn, card.id, reason="worker exited", signal_fn=lambda *_: None)
    # Ready after a restart: the claim is released, so the card's next run claims it afresh.
    assert publication_retry.recover_orphaned_claims(home, "demo") == {"failed": [], "released": [publication_id]}
    [listed] = publications.list_publications(home, "demo", id=publication_id)["publications"]
    assert (listed["status"], listed["delivery_state"]) == ("approved", "queued")
    with connect_closing(board="campaign-demo") as conn:
        dispatch_once(conn, board="campaign-demo", spawn_fn=lambda *_, **__: None)
    again = publications.claim_publication(home, "demo", PUBLISHER, publication_id, 1)
    assert again["status"] == "publishing" and again["task_id"] == card.id


def _frozen_clock(monkeypatch) -> list[datetime]:
    now = [datetime.now(UTC).replace(microsecond=0)]
    monkeypatch.setattr(publications, "_now", lambda: now[0].isoformat())
    return now


def _reclaim(home, publication_id: str, task: str) -> str:
    """The board hands the held card back to the publisher, which claims the same revision again."""
    with connect_closing(board="campaign-demo") as conn:
        result = dispatch_once(conn, board="campaign-demo", spawn_fn=lambda *_, **__: None)
        assert task in [card for card, assignee, *_ in result.spawned if assignee == PUBLISHER]
    return publications.claim_publication(home, "demo", PUBLISHER, publication_id, 1)["claim_token"]


def test_waiting_on_a_persons_captcha_never_uses_up_the_holds(directory_campaign, monkeypatch):
    home, _ = directory_campaign
    publication_id, token = _claimed_browser_listing(home)
    task = publications.get_publication(home, "demo", PUBLISHER, publication_id)["task_id"]
    clock = _frozen_clock(monkeypatch)
    # Nobody is there to tick the box, night after night: the listing keeps waiting for the person, never given up.
    for _ in range(publications.MAX_DELIVERY_WAITS + 2):
        publications.ask_person(home, "demo", PUBLISHER, publication_id, 1, token, "https://tracxn.com/submit",
                                "Tick the box", wait=0)
        listing = publications.retry_publication(home, "demo", PUBLISHER, publication_id, 1, token,
                                                 (clock[0] + timedelta(hours=1)).isoformat(),
                                                 "Solve the CAPTCHA on Tracxn")
        assert listing["status"] == "approved" and listing.get("delivery_waits", 0) == 0
        clock[0] += timedelta(hours=1, minutes=1)
        token = _reclaim(home, publication_id, task)
    # A platform limit still uses one up.
    listing = publications.retry_publication(home, "demo", PUBLISHER, publication_id, 1, token,
                                             (clock[0] + timedelta(hours=1)).isoformat(), "Rate limited")
    assert listing["delivery_waits"] == 1


def test_a_publisher_whose_shell_may_not_write_the_board_parks_the_listing_card_itself_and_gets_it_back(
        directory_campaign, monkeypatch):
    from agent.delegation_context import DELEGATED_CHILD_ENV_MARKER

    home, _ = directory_campaign
    publication_id, token = _claimed_browser_listing(home)
    task = publications.get_publication(home, "demo", PUBLISHER, publication_id)["task_id"]
    clock = _frozen_clock(monkeypatch)
    at = (clock[0] + timedelta(hours=1)).isoformat()
    # The worker's terminal commands run with the board fenced: the CLI may record the wait but not hold the card.
    monkeypatch.setenv(DELEGATED_CHILD_ENV_MARKER, str(kanban_db.kanban_home()))
    waiting = publications.retry_publication(home, "demo", PUBLISHER, publication_id, 1, token, at,
                                             "Retrying the CAPTCHA on the directory")
    monkeypatch.delenv(DELEGATED_CHILD_ENV_MARKER)
    assert waiting["status"] == "approved" and waiting["scheduled_at"] == at
    assert waiting["park_card"] == {"tool": "kanban_schedule", "task_id": task,
                                    "reason": f"Waiting until {at}: Retrying the CAPTCHA on the directory"}
    with connect_closing(board="campaign-demo") as conn:
        card = kanban_db.get_task(conn, task)
        assert card is not None and card.status == "running"
        # The publisher's own kanban_schedule tool ends the run and parks the card.
        assert kanban_db.schedule_task(conn, task, reason=waiting["park_card"]["reason"],
                                       expected_run_id=card.current_run_id)
        result = dispatch_once(conn, board="campaign-demo", spawn_fn=lambda *_, **__: None)
        assert task not in [card for card, *_ in result.spawned]
    clock[0] += timedelta(hours=1, minutes=1)
    # Due again: the board hands the card back to the publisher, which claims the same revision.
    _reclaim(home, publication_id, task)


@pytest.mark.parametrize("parked", [False, True], ids=["held-by-retry", "parked-by-the-publisher"])
def test_the_owner_moves_or_releases_a_listing_held_for_a_later_try(directory_campaign, monkeypatch, parked):
    from agent.delegation_context import DELEGATED_CHILD_ENV_MARKER
    from hermes_cli.oma_workspace.server import WorkspaceError, campaign_publications

    home, _ = directory_campaign
    publication_id, token = _claimed_browser_listing(home)
    task = publications.get_publication(home, "demo", PUBLISHER, publication_id)["task_id"]
    clock = _frozen_clock(monkeypatch)

    def listed():
        [item] = publications.list_publications(home, "demo", id=publication_id)["publications"]
        return item

    def ask(operation, item, **fields):
        return campaign_publications(home / "oma", "demo", publication_id=publication_id, operation=operation,
                                     request={"revision": 1, "schedule_version": item["schedule_version"],
                                              "status": "approved", **fields})

    def hold(token):
        at = (clock[0] + timedelta(hours=1)).isoformat()
        if parked:
            monkeypatch.setenv(DELEGATED_CHILD_ENV_MARKER, str(kanban_db.kanban_home()))
        waiting = publications.retry_publication(home, "demo", PUBLISHER, publication_id, 1, token, at, "The form fails")
        if parked:
            monkeypatch.delenv(DELEGATED_CHILD_ENV_MARKER)
            # Until the publisher's own tool parks the card, its run is still going.
            with pytest.raises(WorkspaceError, match="no longer held"):
                ask("post-now", listed(), approver="operator")
            with connect_closing(board="campaign-demo") as conn:
                assert kanban_db.schedule_task(conn, task, reason=waiting["park_card"]["reason"],
                                               expected_run_id=kanban_db.get_task(conn, task).current_run_id)

    def spawned():
        with connect_closing(board="campaign-demo") as conn:
            return [card for card, *_ in dispatch_once(conn, board="campaign-demo", spawn_fn=lambda *_, **__: None).spawned]

    # While it is being sent the owner can neither move nor release it.
    for operation, fields in (("post-now", {"approver": "operator"}),
                              ("schedule", {"scheduled_at": (clock[0] + timedelta(hours=9)).isoformat()})):
        with pytest.raises(WorkspaceError, match="no longer"):
            ask(operation, listed(), **fields)

    hold(token)
    held = listed()
    assert held["schedule_editable"] and held["can_post_now"]
    later = (clock[0] + timedelta(hours=5)).isoformat()
    moved = ask("schedule", held, scheduled_at=later)
    assert (moved["scheduled_at"], moved["task_id"], moved["approval"]) == (later, task, held["approval"])
    clock[0] += timedelta(hours=2)  # its first retry time passed: the owner's time counts now
    assert task not in spawned()
    clock[0] += timedelta(hours=4)
    token = _reclaim(home, publication_id, task)

    hold(token)
    released = ask("post-now", listed(), approver="operator")
    assert released["scheduled_at"] is None and released["task_id"] == task
    with pytest.raises(WorkspaceError, match="no longer"):
        ask("post-now", listed(), approver="operator")
    token = _reclaim(home, publication_id, task)
    assert task not in spawned()
    publications.finish_publication(home, "demo", PUBLISHER, publication_id, 1, token,
                                    {"provider_id": "tracxn-com:demo", "url": "https://tracxn.com/d/demo"})
    assert listed()["status"] == "published"
    with pytest.raises(WorkspaceError, match="no longer"):
        ask("post-now", listed(), approver="operator")


def test_a_captcha_waits_in_the_open_tab_until_a_person_presses_done(directory_campaign):
    from hermes_cli.oma_workspace.server import WorkspaceError, campaign_publications

    home, _ = directory_campaign
    publication_id, token = _claimed_browser_listing(home)
    page = "https://tracxn.com/submit"
    with pytest.raises(publications.PublicationError, match="does not own"):
        publications.ask_person(home, "demo", PUBLISHER, publication_id, 1, "0" * 32, page, "Solve it.", wait=0)
    with pytest.raises(publications.PublicationError, match="http"):
        publications.ask_person(home, "demo", PUBLISHER, publication_id, 1, token, "file:///etc", "Solve it.", wait=0)
    with pytest.raises(WorkspaceError, match="not waiting for you"):
        campaign_publications(home / "oma", "demo", publication_id=publication_id, operation="person-done",
                              request={"revision": 1, "approver": "operator"})
    reason = "Solve the CAPTCHA on Tracxn, then press Done"
    waiting = publications.ask_person(home, "demo", PUBLISHER, publication_id, 1, token, page, reason, wait=0)
    assert waiting["status"] == "waiting"
    shown = publications.get_publication(home, "demo", PUBLISHER, publication_id)
    assert shown["person_step"]["url"] == page and shown["person_step"]["reason"] == reason
    assert publications.active_person_step(home, "demo", publication_id)["url"] == page
    done = campaign_publications(home / "oma", "demo", publication_id=publication_id, operation="person-done",
                                 request={"revision": 1, "approver": "operator"})
    assert done["person_step"]["done_by"] == "operator"
    assert publications.active_person_step(home, "demo", publication_id) is None
    sleeps = []
    assert publications.ask_person(home, "demo", PUBLISHER, publication_id, 1, token, page, reason,
                                   sleep=sleeps.append) == {"status": "done", "done_by": "operator"}
    assert sleeps == [] and "person_step" not in publications.get_publication(home, "demo", PUBLISHER, publication_id)
    publications.ask_person(home, "demo", PUBLISHER, publication_id, 1, token, page, reason, wait=0)
    finished = publications.finish_publication(home, "demo", PUBLISHER, publication_id, 1, token,
                                               {"provider_id": "tracxn-com:demo"})
    assert finished["status"] == "published" and "person_step" not in finished


def test_the_live_tab_takes_clicks_text_and_keys_only_while_a_person_is_asked(directory_campaign, monkeypatch):
    from hermes_cli.oma_campaigns import directory_live
    from hermes_cli.oma_workspace.server import WorkspaceError, campaign_live_browser

    home, _ = directory_campaign
    publication_id, token = _claimed_browser_listing(home)
    with pytest.raises(WorkspaceError, match="not waiting for you"):
        campaign_live_browser(home / "oma", "demo", publication_id)
    publications.ask_person(home, "demo", PUBLISHER, publication_id, 1, token, "https://tracxn.com/submit",
                            "Solve the CAPTCHA on Tracxn, then press Done", wait=0)
    # This test drives the user's-Chrome path; OMA's own Camofox is the default (next test).
    monkeypatch.setattr(directory_live, "real_browser", lambda *_: True)
    with pytest.raises(WorkspaceError, match="Chrome window isn't open"):
        campaign_live_browser(home / "oma", "demo", publication_id)
    calls = []

    class FakePage:
        def __init__(self, socket_url):
            assert socket_url == "ws://127.0.0.1:9/devtools/page/1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def call(self, method, params=None):
            calls.append((method, params))
            if method == "Page.getLayoutMetrics":
                return {"cssVisualViewport": {"clientWidth": 800, "clientHeight": 600}}
            if method == "Page.captureScreenshot":
                return {"data": "AAAA"}
            if method == "Runtime.evaluate":
                return {"result": {"value": "https://tracxn.com/submit"}}
            return {}

    monkeypatch.setattr(directory_live, "_page_socket", lambda *_: "ws://127.0.0.1:9/devtools/page/1")
    monkeypatch.setattr(directory_live, "_Page", FakePage)
    seen = campaign_live_browser(home / "oma", "demo", publication_id)
    assert seen["image"] == "data:image/jpeg;base64,AAAA" and (seen["width"], seen["height"]) == (800, 600)
    campaign_live_browser(home / "oma", "demo", publication_id, {"type": "click", "x": 40, "y": 50.5})
    assert [params["type"] for method, params in calls if method == "Input.dispatchMouseEvent"] == [
        "mouseMoved", "mousePressed", "mouseReleased"]
    campaign_live_browser(home / "oma", "demo", publication_id, {"type": "text", "text": "hello"})
    campaign_live_browser(home / "oma", "demo", publication_id, {"type": "key", "key": "Enter"})
    assert ("Input.insertText", {"text": "hello"}) in calls
    assert [params["type"] for method, params in calls if method == "Input.dispatchKeyEvent"] == ["keyDown", "keyUp"]
    for bad in ({"type": "click", "x": 900, "y": 1}, {"type": "key", "key": "F12"}, {"type": "eval", "code": "1"},
                {"type": "text", "text": "x" * 501}):
        with pytest.raises(WorkspaceError):
            campaign_live_browser(home / "oma", "demo", publication_id, bad)
    assert directory_live._same_site("www.tracxn.com", "tracxn.com")
    assert not directory_live._same_site("tracxn.com.evil.example", "tracxn.com")


def test_the_publisher_can_switch_to_the_users_chrome_sign_ins_and_back(directory_campaign):
    from hermes_cli.oma_workspace.server import WorkspaceError, campaign_directory_browser

    home, _ = directory_campaign
    profile = home / "profiles" / PUBLISHER
    assert campaign_directory_browser(home / "oma", "demo") == {"campaign_id": "demo", "real_browser": False}
    with pytest.raises(WorkspaceError, match="on or off"):
        campaign_directory_browser(home / "oma", "demo", {"real_browser": "yes"})
    assert campaign_directory_browser(home / "oma", "demo", {"real_browser": True})["real_browser"] is True
    config = read_mapping(profile / "config.yaml")
    assert config["browser"]["use_real_profile"] is True and config["browser"]["headed"] is True
    assert "browser" in config["agent"]["enabled_toolsets"] and "camofox" not in config["agent"]["enabled_toolsets"]
    copies = profile / "browser-profile" / "chrome"
    copies.mkdir(parents=True)
    assert campaign_directory_browser(home / "oma", "demo", {"real_browser": False})["real_browser"] is False
    assert read_mapping(profile / "config.yaml")["browser"]["use_real_profile"] is False
    assert not copies.exists()
    with pytest.raises(WorkspaceError):
        campaign_directory_browser(home / "oma", "other-campaign", {"real_browser": True})


def test_directories_list_a_whole_niche_in_one_call(tmp_path, monkeypatch):
    from hermes_cli.oma_campaigns import directory_catalog

    monkeypatch.setattr(directory_catalog, "_added_path", lambda: tmp_path / "added.json")
    niche = "General startups/SaaS"
    in_catalog = [row for row in directory_catalog._catalog()["directories"] if row.get("niche") == niche]
    assert len(in_catalog) > 100
    # A shortlist is built from this list, so a niche bigger than the old 100-row cap must come back whole.
    listed = directory_catalog.match_directories(niche=niche, limit=1000)
    assert {row["id"] for row in listed} == {row["id"] for row in in_catalog}


def test_directories_rank_free_without_a_badge_first_then_by_domain_rating_not_by_captcha(tmp_path, monkeypatch):
    from hermes_cli.oma_campaigns import directory_catalog

    monkeypatch.setattr(directory_catalog, "_added_path", lambda: tmp_path / "added.json")
    directory_catalog.add_directory("https://newtools.site/", name="NewTools", domain_rating=99, cost="free")
    directory_catalog.add_directory("https://badged.site/", name="Badged", domain_rating=100, cost="free_with_badge")
    directory_catalog.add_directory("https://unrated.site/", name="Unrated", cost="free")
    ranked = directory_catalog.match_directories(limit=100)
    # Free listings with no badge come first, highest Domain Rating first, unrated last in the group; a
    # directory added from the web is ranked with the catalog.
    groups = [directory_catalog.listing_group(row)[0] for row in ranked]
    assert groups == sorted(groups) and "newtools-site" in [row["id"] for row in ranked[:3]]
    assert ranked[0]["listing_group"] == "Free, no badge"
    free = [directory_catalog.domain_rating(row) for row in ranked if row["cost"] == "free"]
    rated = [rating for rating in free if rating is not None]
    assert free[:len(rated)] == sorted(rated, reverse=True) and all(rating is None for rating in free[len(rated):])
    added = directory_catalog.match_directories(niche="Added by a campaign")
    assert [(row["id"], row["listing_group"]) for row in added] == [
        ("newtools-site", "Free, no badge"), ("unrated-site", "Free, no badge"), ("badged-site", "Free with a badge")]
    # A CAPTCHA doesn't push a directory down: the publisher clears it.
    assert any(directory_catalog.has_captcha(row) for row in ranked[:50])
    assert all(row["domain_rating"] >= 50 for row in directory_catalog.match_directories(limit=100, min_dr=50))
    with pytest.raises(ValueError, match="Domain Rating"):
        directory_catalog.add_directory("https://bad.site/", domain_rating=101)
    with pytest.raises(ValueError, match="cost"):
        directory_catalog.add_directory("https://bad.site/", cost="paid")


def test_directories_are_checked_for_an_existing_listing_before_anything_is_drafted(directory_campaign, monkeypatch):
    from types import SimpleNamespace

    from hermes_cli.oma_campaigns import directory_existing

    home, _ = directory_campaign

    class Lookup:
        def __init__(self, receipt):
            self.receipt = receipt

        def status(self, url, submission_id=None):
            assert url == PRODUCT
            return self.receipt

    monkeypatch.setattr(directory_existing, "DIRECTORY_ROUTES", {
        **directory_existing.DIRECTORY_ROUTES,
        "curlship": SimpleNamespace(name="CurlShip", connect=lambda _home: Lookup(
            {"status": "live", "listing_url": "https://curlship.com/l/7"})),
        "shapeless-directory": SimpleNamespace(name="Shapeless Directory", connect=lambda _home: Lookup({"status": "missing"})),
    })
    curlship, shapeless, tracxn = directory_existing.check(home, "demo", ["curlship", "shapeless-directory", "tracxn-com"])
    assert (curlship["listed"], curlship["url"], curlship["how"]) == (True, "https://curlship.com/l/7", "directory lookup")
    assert shapeless["listed"] is False
    # A directory without a lookup is left to the researcher, with exactly what to search for.
    assert tracxn["listed"] is None and "demo.example" in tracxn["search"] and '"Demo"' in tracxn["search"]
    directory_existing.record(home, "demo", "tracxn-com", listed=True, url="https://tracxn.com/d/companies/demo")
    assert directory_existing.check(home, "demo", ["tracxn-com"])[0]["saved"]

    # An already-listed directory gets no new draft; one without the product does.
    copy = {"title": "Demo", "text": '{"tagline":"Approved tagline"}'}
    with pytest.raises(publications.PublicationError, match="already listed on CurlShip"):
        publications.save_publication(home, "demo", AUTHOR, {**DRAFT, "platform": "curlship", "content": copy})
    with pytest.raises(publications.PublicationError, match="already listed on Tracxn"):
        publications.save_publication(home, "demo", AUTHOR, {**DRAFT, "platform": "tracxn-com"})
    assert _prepare(home)  # A directory not recorded as listing the product is drafted as before.

    # Once the new listings are done, each existing one is checked against the approved copy.
    reviewed = directory_existing.mark_reviewed(home, "demo", "curlship", outcome="accurate")
    assert reviewed["review"] == "accurate" and reviewed["reviewed_at"]
    with pytest.raises(directory_existing.ExistingListingError, match="not recorded as already listing"):
        directory_existing.mark_reviewed(home, "demo", "shapeless-directory", outcome="updated")
    with pytest.raises(directory_existing.ExistingListingError, match="no listing link"):
        directory_existing.record(home, "demo", "shapeless-directory", listed=False, url="https://x.example/")



def _form_read(conn, directory, *, title=None, creator="demo__orchestrator", also_after=()):
    """A running form read by the publisher, and the listing card of the writer that waits for it."""
    read = kanban_db.create_task(conn, title=f"Read {directory}'s submit form for Demo", assignee=PUBLISHER,
                                 created_by="demo__orchestrator")
    listing = kanban_db.create_task(conn, title=title or f"Draft Demo's listing for {directory}", assignee=AUTHOR,
                                    created_by=creator, parents=(read, *also_after))
    return read, listing


def _end_read(conn, read):
    claim = kanban_db.claim_task(conn, read, expect_assignee=PUBLISHER)
    assert claim is not None
    assert kanban_db.complete_task(conn, read, summary="Read the form.", expected_run_id=claim.current_run_id)


def _started(conn):
    return [task for task, *_ in dispatch_once(conn, board="campaign-demo", spawn_fn=lambda *_, **__: None).spawned]


@pytest.mark.parametrize("found", ["listed", "skipped", "badge"])
def test_a_form_read_that_rules_its_directory_out_closes_the_listing_card_behind_it(directory_campaign, found):
    """The writer's card started as soon as the read was done and spent a run on saying there was nothing to write: an
    agent may not archive another one's card, whatever the play told it."""
    from hermes_cli.oma_campaigns import directory_existing

    home, _ = directory_campaign
    with connect_closing(board="campaign-demo") as conn:
        read, listing = _form_read(conn, "Tracxn")
        other_read, other = _form_read(conn, "Startup Tracker")
        if found == "listed":
            directory_existing.record(home, "demo", "tracxn-com", listed=True, url="https://tracxn.com/d/demo")
        elif found == "skipped":
            directory_existing.skip(home, "demo", "tracxn-com", "not_a_fit", detail="Funded companies only")
        else:
            badge = directory_existing.badge(home, "demo", "tracxn-com", rule="Free with its badge", route="wait")
            assert "OMA closes" in badge["next"]
        _end_read(conn, read)
        closed = kanban_db.get_task(conn, listing)
        assert closed is not None and closed.status == "archived"
        assert "Tracxn" in kanban_db.list_comments(conn, listing)[-1].body
        # The lead still hears about the read, so it fills the place; the writer has nothing to start.
        started = [kanban_db.get_task(conn, task) for task in _started(conn)]
        assert "demo__orchestrator" in [task.assignee for task in started]
        assert listing not in [task.id for task in started]
        # The other directory's card waits for its own read and is untouched.
        waiting = kanban_db.get_task(conn, other)
        assert waiting is not None and waiting.status == "todo" and other_read != read


def test_a_form_read_leaves_every_card_that_still_has_work(directory_campaign):
    from hermes_cli.oma_campaigns import directory_existing
    from hermes_cli.oma_campaigns.directory_catalog import directory_named_in

    # The longest name counts, and a name two directories share names neither.
    assert directory_named_in("Draft Demo's listing for SaaS AI Tools") == "saasaitools-com"
    assert directory_named_in("Draft Demo's listing for AI Tools") == "aitools-inc"
    assert directory_named_in("Draft Demo's listing for curlship") == "curlship-com"
    assert directory_named_in("Draft Demo's listing for PeerPush") is None
    assert directory_named_in("Write the copy deck") is None

    home, path = directory_campaign
    kept = []
    with connect_closing(board="campaign-demo") as conn:
        def read(directory, then=lambda: None, **card):
            card_read, listing = _form_read(conn, directory, **card)
            then()
            kept.append((directory, listing))
            _end_read(conn, card_read)
            return listing

        # The directory passed, or the read ruled out another one than its card is for.
        read("Tracxn", lambda: directory_existing.record(home, "demo", "tracxn-com", listed=False))
        read("SaaS AI Tools", lambda: directory_existing.skip(home, "demo", "aitools-inc", "same_site"))
        # Known when the card was queued: a badge directory's own work, or a correction of the listing.
        directory_existing.badge(home, "demo", "launched-tools", rule="Free with its badge", route="github")
        directory_existing.record(home, "demo", "uneed-best", listed=True)
        saved = directory_existing.load(home, "demo")
        for name in ("launched-tools", "uneed-best"):
            saved[name]["found_at"] = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
        directory_existing._save(home, "demo", saved)
        read("Launched", lambda: directory_existing.badge(home, "demo", "launched-tools", rule="Its badge", route="github"),
             title="Add the launched-tools badge to the site")
        read("Uneed", lambda: directory_existing.record(home, "demo", "uneed-best", listed=True),
             title="Correct Demo's listing on Uneed")
        # What the read's own agent queued from its answer, and a card that also waits for other work.
        read("Clutch", lambda: directory_existing.record(home, "demo", "clutch-co", listed=True), creator=PUBLISHER,
             title="Compare Demo's listing on Clutch with the deck")
        facts = kanban_db.create_task(conn, title="Collect the facts", assignee=AUTHOR, created_by="demo__orchestrator")
        read("G2", lambda: directory_existing.skip(home, "demo", "g2-com", "paid"), also_after=(facts,))
        # The owner adds badges themselves, so the badge goes on the draft the card writes.
        atomic_config_write(path, {**read_mapping(path), "badge_directories": "owner"})
        read("Springwise", lambda: directory_existing.badge(home, "demo", "springwise-com", rule="Its badge", route="owner"))
        states = {name: kanban_db.get_task(conn, task).status for name, task in kept}
        assert "archived" not in states.values(), states


def test_paid_and_social_sign_in_directories_are_skipped_and_earlier_submissions_count_as_listed(directory_campaign):
    from hermes_cli.oma_campaigns import directory_existing

    home, _ = directory_campaign
    # The publisher meets a paid-only tier: it finishes without asking, and OMA records the skip.
    publication_id, token = _claimed_browser_listing(home)
    with pytest.raises(publications.PublicationError, match="next_step must be one of"):
        publications.finish_publication(home, "demo", PUBLISHER, publication_id, 1, token,
                                        {"error": "Paid listing only", "next_step": "pay"})
    finished = publications.finish_publication(home, "demo", PUBLISHER, publication_id, 1, token,
                                               {"error": "Paid listing only on Tracxn: $49", "next_step": "paid_only"})
    assert finished["status"] == "failed"
    paid = directory_existing.skipped(home, "demo", "tracxn-com")
    assert (paid["skipped"], paid["detail"]) == ("paid", "Paid listing only on Tracxn: $49")
    with pytest.raises(publications.PublicationError, match="OMA skips Tracxn: paid listing only.*free listing is done"):
        publications.save_publication(home, "demo", AUTHOR, {**DRAFT, "platform": "tracxn-com"})
    # A plain "not listed" answer later keeps the skip.
    directory_existing.record(home, "demo", "tracxn-com", listed=False)
    assert directory_existing.skipped(home, "demo", "tracxn-com")["skipped"] == "paid"

    # A directory the catalog shows with only outside-account sign-in is skipped before any draft.
    (social,) = directory_existing.check(home, "demo", ["weliketools-com"])
    assert (social["skipped"], social["how"]) == ("sign_in", "catalog")
    with pytest.raises(publications.PublicationError, match="signs in only with an outside account"):
        publications.save_publication(home, "demo", AUTHOR, {**DRAFT, "platform": "weliketools-com"})

    # A form read that rules a directory out records why, and no draft is saved for it.
    for directory_id, reason, shown in (("trustradius-com", "not_a_fit", "entry rules turn this product down"),
                                        ("earlyhunt-com", "same_site", "the same site as another directory")):
        directory_existing.skip(home, "demo", directory_id, reason, detail="Read on its submit page", how="researcher")
        assert (directory_existing.skipped(home, "demo", directory_id) or {}).get("skipped") == reason
        with pytest.raises(publications.PublicationError, match=shown):
            publications.save_publication(home, "demo", AUTHOR, {**DRAFT, "platform": directory_id})
    with pytest.raises(directory_existing.ExistingListingError, match="The reason is"):
        directory_existing.skip(home, "demo", "saashub-com", "too_slow")

    # A directory OMA already sent the product to, in any campaign, counts as listed in a fresh check.
    sent_id, sent_token = _claimed_browser_listing(home, "dodopayments-com")
    publications.finish_publication(home, "demo", PUBLISHER, sent_id, 1, sent_token,
                                    {"provider_id": "dodopayments-com:demo", "url": "https://index.example/demo"})
    assert directory_existing.sync_submitted(home, "demo")[0]["directory"] == "dodopayments-com"
    (dodo,) = directory_existing.check(home, "demo", ["dodopayments-com"])
    assert (dodo["listed"], dodo["url"]) == (True, "https://index.example/demo")
    assert [item["directory"] for item in directory_existing.load(home, "demo").values()
            if item.get("skipped") == "paid"] == ["tracxn-com"]


def test_parallel_listing_checks_keep_what_every_agent_saved(directory_campaign, monkeypatch):
    from hermes_cli.oma_campaigns import directory_existing

    home, _ = directory_campaign
    directory_existing.record(home, "demo", "tracxn-com", listed=True, url="https://tracxn.com/d/companies/demo")
    directory_existing.skip(home, "demo", "weliketools-com", "captcha")
    changes = (
        lambda: directory_existing.record(home, "demo", "openalternative-co", listed=False),
        lambda: directory_existing.skip(home, "demo", "aivalley-ai", "broken"),
        lambda: directory_existing.badge(home, "demo", "launched-tools", rule="Free with its badge", route="skip"),
        lambda: directory_existing.mark_reviewed(home, "demo", "tracxn-com", outcome="accurate"),
        lambda: directory_existing.unskip(home, "demo", "captcha"),
    )
    # Every change waits after its read until the others have read too, unless they are kept out until its write.
    together, load = Barrier(len(changes)), directory_existing.load

    def read(*args):
        records = load(*args)
        with suppress(BrokenBarrierError):
            together.wait(timeout=1)
        return records

    monkeypatch.setattr(directory_existing, "load", read)
    with ThreadPoolExecutor(len(changes)) as pool:
        for change in [pool.submit(change) for change in changes]:
            change.result(timeout=30)
    saved = load(home, "demo")
    assert set(saved) == {"tracxn-com", "openalternative-co", "aivalley-ai", "launched-tools"}
    assert saved["tracxn-com"]["review"] == "accurate"


def test_directory_search_leaves_out_social_sign_in_only_directories_unless_asked():
    from hermes_cli.oma_campaigns.directory_catalog import match_directories, social_sign_in_only

    assert social_sign_in_only({"sign_in": ["Google", "GitHub"]})
    assert social_sign_in_only({"sign_in": ["Google", "GitHub", "Microsoft", "Discord"]})
    assert not social_sign_in_only({"sign_in": ["Google", "Email"]}) and not social_sign_in_only({"sign_in": []})
    found = {item["id"] for item in match_directories("tools", limit=100, skip_social_sign_in=True)}
    everything = {item["id"] for item in match_directories("tools", limit=100)}
    assert "weliketools-com" in everything and "weliketools-com" not in found


def test_a_person_step_keeps_the_tab_open_and_says_when_the_browser_closed_it(directory_campaign, monkeypatch):
    from hermes_cli.oma_campaigns import directory_live

    home, _ = directory_campaign
    publication_id, token = _claimed_browser_listing(home)
    page, reason = "https://tracxn.com/submit", "Solve the CAPTCHA on Tracxn, then press Done"
    touches, open_tab = [], [True]

    def keep_open(_home, campaign_id, step):
        touches.append((campaign_id, step["url"]))
        return open_tab[0]

    monkeypatch.setattr(directory_live, "keep_open", keep_open)
    clock = iter(range(0, 10_000, 30))
    monkeypatch.setattr(publications.time, "monotonic", lambda: next(clock))
    waiting = publications.ask_person(home, "demo", PUBLISHER, publication_id, 1, token, page, reason,
                                      wait=120, sleep=lambda _: None)
    assert waiting["status"] == "waiting" and touches and set(touches) == {("demo", page)}
    open_tab[0] = False
    closed = publications.ask_person(home, "demo", PUBLISHER, publication_id, 1, token, page, reason,
                                     wait=120, sleep=lambda _: None)
    assert closed["status"] == "tab_closed"
    # Nothing is left waiting on a tab that is gone, so Approvals stops showing it.
    assert publications.active_person_step(home, "demo", publication_id) is None
    assert "`tab_closed`" in publication_tasks._task_body(publication_id, 1, web_listing=True, captcha="ask")


def test_the_live_tab_uses_omas_own_camofox_browser_by_default(directory_campaign, monkeypatch):
    import base64
    import requests

    from hermes_cli.config import atomic_config_replace
    from hermes_cli.oma_workspace.server import WorkspaceError, campaign_live_browser

    home, _ = directory_campaign
    publication_id, token = _claimed_browser_listing(home)
    publications.ask_person(home, "demo", PUBLISHER, publication_id, 1, token, "https://tracxn.com/submit",
                            "Solve the CAPTCHA on Tracxn, then press Done", wait=0)
    profile = home / "profiles" / PUBLISHER
    with pytest.raises(WorkspaceError, match="OMA's browser isn't set up"):
        campaign_live_browser(home / "oma", "demo", publication_id)
    config = read_mapping(profile / "config.yaml")
    atomic_config_replace(profile / "config.yaml", {**config, "browser": {"camofox": {"user_id": "oma-demo__publisher"}}})
    with (profile / ".env").open("a", encoding="utf-8") as env:
        env.write("CAMOFOX_URL=http://127.0.0.1:9377\nCAMOFOX_API_KEY=fixture-camofox-key\n")

    png = b"\x89PNG\r\n\x1a\n" + b"\0\0\0\rIHDR" + (1280).to_bytes(4, "big") + (720).to_bytes(4, "big") + b"rest"
    sent = []

    class Reply:
        def __init__(self, status=200, body=None, content=b""):
            self.status_code, self.ok, self._body, self.content = status, status < 400, body, content

        def json(self):
            return self._body

    tabs = [{"tabId": "t-other", "url": "https://example.org/"}, {"tabId": "t-1", "url": "https://www.tracxn.com/submit"}]

    def fake(method, url, *, headers, timeout, **kwargs):
        assert headers == {"Authorization": "Bearer fixture-camofox-key"} and url.startswith("http://127.0.0.1:9377/")
        path = url.removeprefix("http://127.0.0.1:9377")
        sent.append((method, path, kwargs.get("json"), kwargs.get("params")))
        if path == "/tabs":
            assert kwargs["params"] == {"userId": "oma-demo__publisher"}
            return Reply(body={"tabs": tabs})
        if path == "/tabs/t-1/screenshot":
            return Reply(content=png)
        return Reply(body={"ok": True})

    monkeypatch.setattr(requests, "request", fake)
    from hermes_cli.oma_campaigns import directory_live

    monkeypatch.setattr(directory_live, "_touched", {})
    seen = campaign_live_browser(home / "oma", "demo", publication_id)
    assert (seen["width"], seen["height"], seen["url"]) == (1280, 720, "https://www.tracxn.com/submit")
    assert seen["image"] == "data:image/png;base64," + base64.b64encode(png).decode()
    campaign_live_browser(home / "oma", "demo", publication_id, {"type": "click", "x": 40, "y": 50.5})
    campaign_live_browser(home / "oma", "demo", publication_id, {"type": "text", "text": "hello"})
    campaign_live_browser(home / "oma", "demo", publication_id, {"type": "key", "key": "Enter"})
    campaign_live_browser(home / "oma", "demo", publication_id, {"type": "scroll", "dy": 300})
    # A drag-to-match puzzle: the person presses on a piece, moves and lets go.
    campaign_live_browser(home / "oma", "demo", publication_id,
                          {"type": "drag", "x": 120, "y": 300, "toX": 640, "toY": 410.5})
    posts = [(path, body) for method, path, body, _ in sent if method == "POST"]
    assert posts == [
        # Watching the tab keeps it open: Camofox closes a tab after five idle minutes, and a screenshot doesn't count.
        ("/tabs/t-1/evaluate", {"userId": "oma-demo__publisher", "expression": "document.readyState"}),
        ("/tabs/t-1/click", {"userId": "oma-demo__publisher", "coordinates": {"x": 40.0, "y": 50.5}}),
        ("/tabs/t-1/type", {"userId": "oma-demo__publisher", "text": "hello", "mode": "keyboard"}),
        ("/tabs/t-1/press", {"userId": "oma-demo__publisher", "key": "Enter"}),
        ("/tabs/t-1/mouse-wheel", {"userId": "oma-demo__publisher", "deltaY": 300}),
        ("/tabs/t-1/drag", {"userId": "oma-demo__publisher", "start": {"x": 120.0, "y": 300.0},
                            "end": {"x": 640.0, "y": 410.5}}),
    ]
    with pytest.raises(WorkspaceError, match="Click inside the page"):
        campaign_live_browser(home / "oma", "demo", publication_id,
                              {"type": "drag", "x": 10, "y": 10, "toX": 1500, "toY": 10})
    with pytest.raises(WorkspaceError, match="Click inside the page"):
        campaign_live_browser(home / "oma", "demo", publication_id, {"type": "click", "x": 1300, "y": 1})
    tabs[:] = [{"tabId": "t-other", "url": "https://example.org/"}]
    # Gone, not a conflict: the Console has OMA open the page again instead of leaving the person stuck.
    with pytest.raises(WorkspaceError, match="tab on tracxn.com is no longer open") as gone:
        campaign_live_browser(home / "oma", "demo", publication_id)
    assert gone.value.status == 410


def test_a_person_sees_the_publishers_real_browser_screen_while_they_are_asked(directory_campaign, monkeypatch):
    import requests

    from hermes_cli.config import atomic_config_replace
    from hermes_cli.oma_campaigns import directory_live
    from hermes_cli.oma_workspace.server import WorkspaceError, campaign_live_screen, campaign_publications

    home, _ = directory_campaign
    publication_id, token = _claimed_browser_listing(home)
    profile = home / "profiles" / PUBLISHER
    atomic_config_replace(profile / "config.yaml", {**read_mapping(profile / "config.yaml"),
                                                    "browser": {"camofox": {"user_id": "oma-demo__publisher"}}})
    with (profile / ".env").open("a", encoding="utf-8") as env:
        env.write("CAMOFOX_URL=http://127.0.0.1:9377\nCAMOFOX_API_KEY=fixture-camofox-key\n")
    sent, screen_on = [], {"running": False}

    class Reply:
        status_code, ok = 200, True

        def __init__(self, body):
            self._body = body

        def json(self):
            return self._body

    def fake(method, url, *, headers, timeout, **kwargs):
        path = url.removeprefix("http://127.0.0.1:9377")
        sent.append((method, path, kwargs.get("json")))
        if path == "/vnc/status":
            return Reply(dict(screen_on))
        if path == "/tabs":
            return Reply({"tabs": [{"tabId": "t-2", "url": "https://tracxn.com/submit"},
                                   {"tabId": "t-other", "url": "https://example.org/"}]})
        return Reply({"ok": True})

    monkeypatch.setattr(requests, "request", fake)
    monkeypatch.setattr(directory_live, "_touched", {})
    # Nothing to show before the publisher asks.
    with pytest.raises(WorkspaceError, match="not waiting for you"):
        campaign_live_screen(home / "oma", "demo", publication_id)
    publications.ask_person(home, "demo", PUBLISHER, publication_id, 1, token, "https://tracxn.com/submit",
                            "Tick the Cloudflare box on Tracxn, then press Done", wait=0)
    # An older Camofox without its screen: the Console keeps the picture.
    with pytest.raises(WorkspaceError, match="screen is off"):
        campaign_live_screen(home / "oma", "demo", publication_id)
    screen_on["running"] = True
    shown = campaign_live_screen(home / "oma", "demo", publication_id)
    # The screen sits on the loopback port after the API, behind the password the oma CLI gives Camofox.
    assert shown == {"port": 9378, "password": "5f9569b9",  # the oma CLI pins the same value
                     "url": "https://tracxn.com/submit", "reason": "Tick the Cloudflare box on Tracxn, then press Done"}
    # The asked tab, not the newest one, comes to the front, and the screen keeps it open like the picture does.
    posts = [(path, body) for method, path, body in sent if method == "POST"]
    assert ("/tabs/t-2/activate", {"userId": "oma-demo__publisher"}) in posts
    assert ("/tabs/t-2/evaluate", {"userId": "oma-demo__publisher", "expression": "document.readyState"}) in posts
    # A campaign on the user's own Chrome has no Camofox screen to show.
    atomic_config_replace(profile / "config.yaml", {**read_mapping(profile / "config.yaml"),
                                                    "browser": {"use_real_profile": True}})
    with pytest.raises(WorkspaceError, match="uses your Chrome"):
        campaign_live_screen(home / "oma", "demo", publication_id)
    # Once the person presses Done the screen closes: the Console's relay asks again and is refused.
    atomic_config_replace(profile / "config.yaml", {**read_mapping(profile / "config.yaml"),
                                                    "browser": {"camofox": {"user_id": "oma-demo__publisher"}}})
    campaign_publications(home / "oma", "demo", publication_id=publication_id, operation="person-done",
                          request={"revision": 1, "approver": "operator"})
    with pytest.raises(WorkspaceError, match="not waiting for you"):
        campaign_live_screen(home / "oma", "demo", publication_id)


def test_on_the_desktop_a_person_gets_the_publishers_browser_as_a_window(directory_campaign, monkeypatch):
    import requests

    from hermes_cli.config import atomic_config_replace
    from hermes_cli.oma_campaigns import directory_live
    from hermes_cli.oma_workspace.server import WorkspaceError, campaign_live_browser, campaign_live_screen

    home, _ = directory_campaign
    publication_id, token = _claimed_browser_listing(home)
    profile = home / "profiles" / PUBLISHER
    atomic_config_replace(profile / "config.yaml", {**read_mapping(profile / "config.yaml"),
                                                    "browser": {"camofox": {"user_id": "oma-demo__publisher"}}})
    with (profile / ".env").open("a", encoding="utf-8") as env:
        env.write("CAMOFOX_URL=http://127.0.0.1:9377\nCAMOFOX_API_KEY=fixture-camofox-key\n")
    sent, window, tabs = [], {"state": "closed"}, [{"tabId": "t-2", "url": "https://tracxn.com/submit"}]

    class Reply:
        def __init__(self, body, status_code=200):
            self._body, self.status_code, self.ok = body, status_code, status_code < 400

        def json(self):
            return self._body

    def fake(method, url, *, headers, timeout, **kwargs):
        path = url.removeprefix("http://127.0.0.1:9377")
        sent.append((method, path, kwargs.get("json")))
        if path == "/vnc/status":
            return Reply({}, 404)
        if path == "/oma/window":
            if window["state"] == "unknown":
                return Reply({"error": "Not found"}, 404)
            if window["state"] == "busy":
                return Reply({"error": "The browser didn't start."}, 503)
            if method == "POST":
                window["state"] = "opening" if kwargs["json"]["open"] else "done"
            return Reply(dict(window))
        return Reply({"tabs": list(tabs)} if path == "/tabs" else {"ok": True})

    def shown(state, failed=False):
        return {"mode": "window", "state": state, "failed": failed, "url": "https://tracxn.com/submit",
                "reason": "Sign in to Tracxn, then press Done"}

    monkeypatch.setattr(requests, "request", fake)
    monkeypatch.setattr(directory_live, "_touched", {})
    publications.ask_person(home, "demo", PUBLISHER, publication_id, 1, token, "https://tracxn.com/submit",
                            "Sign in to Tracxn, then press Done", wait=0)
    root = home / "oma"

    # Without the app nothing knows about windows: this is the server version, whose browser has no such address.
    monkeypatch.delenv("OMA_DESKTOP", raising=False)
    sent.clear()
    with pytest.raises(WorkspaceError, match="no longer open"):
        campaign_live_screen(root, "demo", publication_id)
    with pytest.raises(WorkspaceError, match="Send a click, drag, text, key or scroll"):
        campaign_live_browser(root, "demo", publication_id, {"type": "window", "open": True})
    assert [path for _, path, _ in sent] == ["/tabs", "/vnc/status"]

    monkeypatch.setenv("OMA_DESKTOP", "1")
    assert campaign_live_screen(root, "demo", publication_id) == shown("closed")
    assert campaign_live_browser(root, "demo", publication_id, {"type": "window", "open": True}) == shown("opening")
    # While the page moves to the window, its tabs are left alone: asking about them would wait for the move.
    sent.clear()
    assert campaign_live_screen(root, "demo", publication_id) == shown("opening")
    assert sent == [("GET", "/oma/window", None)]
    # A sign-in leads over another site. That is no lost page, and nobody closes it as a finished card's page.
    window["state"], tabs[:] = "open", [{"tabId": "t-2", "url": "https://accounts.google.com/signin"}]
    assert campaign_live_screen(root, "demo", publication_id) == shown("open")
    step = directory_live._step(home, "demo", publication_id)
    directory_live._touched.clear()
    sent.clear()
    assert directory_live.keep_open(home, "demo", step) is True
    # The app keeps the pages of a window awake itself. Asking for one whose window the person closed would open it again.
    assert not [path for method, path, _ in sent if method == "POST"]
    sent.clear()
    assert directory_live.close_finished_tabs(home, "demo", {"tracxn.com"}) == 0
    assert not [method for method, _, _ in sent if method == "DELETE"]
    assert campaign_live_browser(root, "demo", publication_id, {"type": "window", "open": False}) == shown("done")
    # Once the person is done, or has closed the window, a page on another site is some other card's: the asked one is
    # gone, as before, and finished cards' pages are closed again, although the agent may use the window for long.
    for state in ("done", "closed"):
        window["state"] = state
        with pytest.raises(WorkspaceError, match="no longer open") as gone:
            campaign_live_screen(root, "demo", publication_id)
        assert gone.value.status == 410
        directory_live._touched.clear()
        assert directory_live.keep_open(home, "demo", step) is False
        assert directory_live.close_finished_tabs(home, "demo", {"tracxn.com"}) == 1
    # A browser that knows no windows is a broken setup, not a lost page: OMA must not open the page again and again.
    window["state"], tabs[:] = "unknown", [{"tabId": "t-2", "url": "https://tracxn.com/submit"}]
    for call in (lambda: campaign_live_screen(root, "demo", publication_id),
                 lambda: campaign_live_browser(root, "demo", publication_id, {"type": "window", "open": True})):
        with pytest.raises(WorkspaceError, match="Restart OMA") as broken:
            call()
        assert broken.value.status == 502  # it will not pass, so Approvals shows the words
    # Without a window nobody works in one. So a waiting card's page is still kept awake, and a lost one is still noticed.
    directory_live._touched.clear()
    sent.clear()
    assert directory_live.keep_open(home, "demo", step) is True
    assert [path for method, path, _ in sent if method == "POST"]
    tabs[:] = [{"tabId": "t-2", "url": "https://other.example/"}]
    directory_live._touched.clear()
    assert directory_live.keep_open(home, "demo", step) is False
    assert directory_live.close_finished_tabs(home, "demo", {"tracxn.com"}) == 1
    window["state"] = "busy"
    with pytest.raises(WorkspaceError, match="did not answer") as passing:
        campaign_live_screen(root, "demo", publication_id)
    assert passing.value.status == 503
    # That passes, and the person may be working there: nothing is closed, and no page counts as lost.
    assert directory_live.keep_open(home, "demo", step) is True
    assert directory_live.close_finished_tabs(home, "demo", {"tracxn.com"}) == 0
    window["state"] = "closed"
    tabs[:] = [{"tabId": "t-2", "url": "https://tracxn.com/submit"}]
    # While the pages are on the way, a question about them waits until they are there, and every campaign waits with it.
    (home / "oma" / "campaigns" / "demo" / publications.BROWSER_STEPS).touch()
    monkeypatch.setattr(directory_live, "_closed", set())
    with monkeypatch.context() as patched:
        patched.setattr(publications, "open_browser_steps", lambda *_: [
            {**step, "waits": True, "asked_at": "2026-12-31T04:00:00Z", "task_id": "t_0123abcd", "board": "campaign-demo"}])
        for state in ("opening", "closing", "open", "done", "closed"):
            window["state"] = state
            sent.clear()
            directory_live.keep_asked_pages_open(home)
            assert (("GET", "/tabs", None) in sent) is (state in ("open", "done", "closed")), state
            sent.clear()
            assert directory_live.close_finished_tabs(home, "demo", {"tracxn.com"}) == 0
            assert (("GET", "/tabs", None) in sent) is (state in ("done", "closed")), state
    assert not directory_live._closed
    window["error"] = "spawn failed"
    assert campaign_live_screen(root, "demo", publication_id) == shown("closed", failed=True)
    for wrong in ({"type": "window"}, {"type": "window", "open": "yes"}, {"type": "window", "open": True, "url": "x"}):
        with pytest.raises(WorkspaceError, match="Open the window"):
            campaign_live_browser(root, "demo", publication_id, wrong)
    # Only the person's own Chrome has the picture there. Approvals knows it by its status, which nothing else has.
    atomic_config_replace(profile / "config.yaml", {**read_mapping(profile / "config.yaml"), "browser": {"use_real_profile": True}})
    for status in (406, 409):
        with pytest.raises(WorkspaceError, match="uses your Chrome") as chrome:
            campaign_live_screen(root, "demo", publication_id)
        assert chrome.value.status == status
        monkeypatch.delenv("OMA_DESKTOP", raising=False)  # and on a server as before


def test_on_the_desktop_done_on_one_card_leaves_the_window_to_the_card_the_person_still_works_on(tmp_path, monkeypatch):
    from hermes_cli.oma_campaigns import directory_live

    window, waiting, told = {"state": "closed"}, {"card-a", "card-b", "card-c"}, []

    class Browser(directory_live._Camofox):
        def __init__(self, *_):
            self._user = "oma-demo__publisher"

        def window(self, opened=None):
            if opened is not None:
                told.append(opened)
                window["state"] = "open" if opened else "done"
            return dict(window)

    def step(_home, _campaign, card):
        if card not in waiting:
            raise directory_live.LiveBrowserError(409, "This listing is not waiting for you in the browser.")
        return {"url": f"https://{card}.example/submit", "reason": "Sign in"}

    def press(card, opened):
        return directory_live.act(tmp_path, "demo", card, {"type": "window", "open": opened})["state"]

    monkeypatch.setenv("OMA_DESKTOP", "1")
    monkeypatch.setattr(directory_live, "_Camofox", Browser)
    monkeypatch.setattr(directory_live, "_CamofoxTab", lambda *_: None)
    monkeypatch.setattr(directory_live, "_step", step)
    monkeypatch.setattr(directory_live, "keep_open", lambda *_: True)
    monkeypatch.setattr(directory_live, "real_browser", lambda *_: False)

    # Opened from B. A never opened it, but its Done says so too.
    assert press("card-b", True) == "open"
    assert press("card-a", False) == "open"
    assert told == [True]
    # The person asked for the window on both. Done on both at once, before OMA knows that either step is over.
    assert press("card-a", True) == "open"
    assert press("card-b", False) == "open"
    assert press("card-a", False) == "done"
    # C waits too, and the person paged past it: the window doesn't stay on the screen for that.
    assert press("card-a", True) == "open"
    assert directory_live.screen(tmp_path, "demo", "card-c")["state"] == "open"
    assert press("card-a", False) == "done"
    # B is over from elsewhere, such as the chat.
    assert press("card-b", True) == "open"
    assert press("card-a", True) == "open"
    waiting.remove("card-b")
    assert press("card-a", False) == "done"
    # The person has closed the window, so what they looked at in it doesn't count for the next one.
    waiting.add("card-b")
    assert press("card-b", True) == "open"
    window["state"] = "closed"
    assert press("card-a", True) == "open"
    assert press("card-a", False) == "done"


def test_asking_a_person_closes_finished_cards_tabs_but_keeps_every_asked_page(directory_campaign, monkeypatch):
    import requests

    home, _ = directory_campaign
    publication_id, token = _claimed_browser_listing(home)
    # No browser set up: asking still works, nothing is closed.
    publications.ask_person(home, "demo", PUBLISHER, publication_id, 1, token, "https://tracxn.com/submit",
                            "Tick the box on Tracxn", wait=0)
    profile = home / "profiles" / PUBLISHER
    config = read_mapping(profile / "config.yaml")
    atomic_config_replace(profile / "config.yaml", {**config, "browser": {"camofox": {"user_id": "oma-demo__publisher"}}})
    with (profile / ".env").open("a", encoding="utf-8") as env:
        env.write("CAMOFOX_URL=http://127.0.0.1:9377\nCAMOFOX_API_KEY=fixture-camofox-key\n")
    tabs = [{"tabId": "t-tracxn", "url": "https://www.tracxn.com/submit"},
            {"tabId": "t-done", "url": "https://peerpush.com/p/adlume"},
            {"tabId": "t-sign-up", "url": "https://alternativeto.net/account/signup"},
            {"tabId": "t-old", "url": "https://smollaunch.com/dashboard"}]

    class Reply:
        def __init__(self, body):
            self.status_code, self.ok, self._body = 200, True, body

        def json(self):
            return self._body

    def fake(method, url, *, headers, timeout, params=None, json=None, **_):
        path = url.removeprefix("http://127.0.0.1:9377")
        assert (params or json)["userId"] == "oma-demo__publisher"  # the add-on takes the session in the body
        if method == "DELETE":
            tabs[:] = [tab for tab in tabs if f"/tabs/{tab['tabId']}" != path]
        return Reply({"tabs": list(tabs)})

    monkeypatch.setattr(requests, "request", fake)
    with connect_closing(board="campaign-demo") as conn:
        for card in kanban_db.list_tasks(conn, status="running", assignee=PUBLISHER):
            assert kanban_db.complete_task(conn, card.id, summary="Done.", expected_run_id=card.current_run_id)
        card_id = kanban_db.create_task(conn, title="Sign up on AlternativeTo and read its add-app form",
                                        assignee=PUBLISHER, created_by="directory-listings__orchestrator")
        dispatch_once(conn, board="campaign-demo", spawn_fn=lambda *_, **__: None)
    publications.ask_browser_step(home, "demo", PUBLISHER, card_id, "https://alternativeto.net/account/signup",
                                  "Solve the hCaptcha on AlternativeTo's sign-up")
    # The listing still waiting on Tracxn keeps its tab; finished cards' tabs go.
    assert [tab["tabId"] for tab in tabs] == ["t-tracxn", "t-sign-up"]


def test_a_sign_up_card_hands_only_the_captcha_to_a_person_and_carries_on_after_done(directory_campaign):
    from hermes_cli.oma_workspace.server import WorkspaceError, campaign_browser_step

    home, _ = directory_campaign
    page = "https://alternativeto.net/account/signup"
    with connect_closing(board="campaign-demo") as conn:
        for card in kanban_db.list_tasks(conn, status="running", assignee=PUBLISHER):
            assert kanban_db.complete_task(conn, card.id, summary="Done.", expected_run_id=card.current_run_id)
        card_id = kanban_db.create_task(conn, title="Sign up on AlternativeTo and read its add-app form",
                                        assignee=PUBLISHER, created_by="directory-listings__orchestrator")
        dispatch_once(conn, board="campaign-demo", spawn_fn=lambda *_, **__: None)
        assert kanban_db.get_task(conn, card_id).status == "running"
    reason = "Tick the Cloudflare box on AlternativeTo's sign-up"
    with pytest.raises(publications.PublicationError, match="Only the campaign publisher"):
        publications.ask_browser_step(home, "demo", AUTHOR, card_id, page, reason)
    with pytest.raises(publications.PublicationError, match="http"):
        publications.ask_browser_step(home, "demo", PUBLISHER, card_id, "file:///etc", reason)
    with pytest.raises(publications.PublicationError, match="own running card"):
        publications.ask_browser_step(home, "demo", PUBLISHER, "t_00000000", page, reason)
    asked = publications.ask_browser_step(home, "demo", PUBLISHER, card_id, page, reason)
    # The publisher blocks its own card (its terminal may not write the board) and ends the run.
    assert asked["status"] == "asked" and asked["block_card"]["tool"] == "kanban_block"
    assert asked["block_card"]["task_id"] == card_id and "OMA does the rest itself" in asked["block_card"]["reason"]
    # A solved check expires before the card's next run: the person presses the form's own button straight after it.
    assert "press the page's own button right away" in asked["block_card"]["reason"]
    # Nothing to show while the card still runs: the step opens once it blocks on it.
    with pytest.raises(WorkspaceError, match="not waiting for you"):
        campaign_browser_step(home / "oma", "demo", card_id)
    with connect_closing(board="campaign-demo") as conn:
        run_id = kanban_db.get_task(conn, card_id).current_run_id
        assert kanban_db.block_task(conn, card_id, reason=asked["block_card"]["reason"], expected_run_id=run_id)
    shown = campaign_browser_step(home / "oma", "demo", card_id)
    assert (shown["url"], shown["reason"]) == (page, reason)
    # The person answers Done in Approvals: the card runs again and the step is over.
    with connect_closing(board="campaign-demo") as conn:
        assert kanban_db.unblock_task(conn, card_id)
    with pytest.raises(WorkspaceError, match="not waiting for you"):
        campaign_browser_step(home / "oma", "demo", card_id)
    with pytest.raises(WorkspaceError, match="Task not found"):
        campaign_browser_step(home / "oma", "demo", "../t_0")


def test_the_page_behind_a_blocked_card_stays_open_until_the_person_comes(directory_campaign, monkeypatch):
    """The card's run ended when it asked, so only the dispatcher's tick uses the page and keeps it from closing as idle."""
    import requests

    from gateway.kanban_watchers_dispatcher import _KanbanDispatcher
    from hermes_cli.config import atomic_config_replace

    home, _ = directory_campaign
    profile = home / "profiles" / PUBLISHER
    atomic_config_replace(profile / "config.yaml", {**read_mapping(profile / "config.yaml"),
                                                    "browser": {"camofox": {"user_id": "oma-demo__publisher"}}})
    with (profile / ".env").open("a", encoding="utf-8") as env:
        env.write("CAMOFOX_URL=http://127.0.0.1:9377\nCAMOFOX_API_KEY=fixture-camofox-key\n")
    used = []

    class Reply:
        status_code, ok = 200, True

        def json(self):
            return {"tabs": [{"tabId": "t-1", "url": "https://alternativeto.net/account/signup"}]}

    def fake(method, url, **_):
        # Asking first looks for a check the owner can tick in their own browser; this page has another kind.
        if method == "POST" and not url.endswith("/captcha/handover"):
            used.append(url.removeprefix("http://127.0.0.1:9377"))
        return Reply()

    monkeypatch.setattr(requests, "request", fake)
    keep_open = _KanbanDispatcher._keep_asked_pages_open
    with connect_closing(board="campaign-demo") as conn:
        for card in kanban_db.list_tasks(conn, status="running", assignee=PUBLISHER):
            assert kanban_db.complete_task(conn, card.id, summary="Done.", expected_run_id=card.current_run_id)
        card_id = kanban_db.create_task(conn, title="Read AlternativeTo's add-app form", assignee=PUBLISHER,
                                        created_by="directory-listings__orchestrator")
        dispatch_once(conn, board="campaign-demo", spawn_fn=lambda *_, **__: None)
        asked = publications.ask_browser_step(home, "demo", PUBLISHER, card_id,
                                              "https://alternativeto.net/account/signup", "Tick the Cloudflare box")
        keep_open()
        assert not used  # the card still runs: its own run uses the page
        run_id = kanban_db.get_task(conn, card_id).current_run_id
        assert kanban_db.block_task(conn, card_id, reason=asked["block_card"]["reason"], expected_run_id=run_id)
        keep_open()
        assert used == ["/tabs/t-1/evaluate"]
        # Once the person answered, the page is the publisher's again.
        assert kanban_db.unblock_task(conn, card_id)
        keep_open()
        assert len(used) == 1


def test_a_page_nobody_came_to_for_a_day_is_let_go(directory_campaign):
    from datetime import UTC, datetime, timedelta

    home, _ = directory_campaign
    with connect_closing(board="campaign-demo") as conn:
        for card in kanban_db.list_tasks(conn, status="running", assignee=PUBLISHER):
            assert kanban_db.complete_task(conn, card.id, summary="Done.", expected_run_id=card.current_run_id)
        card_id = kanban_db.create_task(conn, title="Read AlternativeTo's add-app form", assignee=PUBLISHER,
                                        created_by="directory-listings__orchestrator")
        dispatch_once(conn, board="campaign-demo", spawn_fn=lambda *_, **__: None)
        asked = publications.ask_browser_step(home, "demo", PUBLISHER, card_id, "https://alternativeto.net/", "Tick it")
        run_id = kanban_db.get_task(conn, card_id).current_run_id
        assert kanban_db.block_task(conn, card_id, reason=asked["block_card"]["reason"], expected_run_id=run_id)
    now = datetime.now(UTC)
    assert [step["waits"] for step in publications.open_browser_steps(home, "demo", now - timedelta(days=1))] == [True]
    assert publications.open_browser_steps(home, "demo", now + timedelta(seconds=1)) == []


def test_only_the_pages_asked_last_are_kept_over_all_campaigns(tmp_path, monkeypatch):
    """Every campaign shares one browser, and past its memory limit it restarts and closes every page."""
    from contextlib import nullcontext
    from types import SimpleNamespace

    from hermes_cli.oma_campaigns import directory_live

    asked = {"alpha": ["2035-01-01T09:00", "2035-01-01T12:00"], "beta": ["2035-01-01T10:00", "2035-01-01T11:00"]}
    for campaign_id in asked:
        (tmp_path / "oma" / "campaigns" / campaign_id).mkdir(parents=True)
        (tmp_path / "oma" / "campaigns" / campaign_id / publications.BROWSER_STEPS).write_text("{}", encoding="utf-8")
    # The card asked last runs again: it uses its page itself, and no older card's page takes its place meanwhile.
    monkeypatch.setattr(publications, "open_browser_steps", lambda _home, campaign_id, _since: [
        {"asked_at": at, "waits": not at.endswith("12:00")} for at in asked[campaign_id]])
    kept = []
    monkeypatch.setattr(directory_live, "_tab", lambda _home, campaign_id, step: nullcontext(
        SimpleNamespace(touch=lambda: kept.append((campaign_id, step["asked_at"][-5:])))))
    directory_live.keep_asked_pages_open(tmp_path)
    assert kept == [("beta", "11:00"), ("beta", "10:00")]


def _ask_for_a_page(home, conn, card_id=None):
    """A publisher card blocked on a step in the browser: a new one, or *card_id* asking again on its next run."""
    if card_id is None:
        for card in kanban_db.list_tasks(conn, status="running", assignee=PUBLISHER):
            assert kanban_db.complete_task(conn, card.id, summary="Done.", expected_run_id=card.current_run_id)
        card_id = kanban_db.create_task(conn, title="Read AlternativeTo's add-app form", assignee=PUBLISHER,
                                        created_by="directory-listings__orchestrator")
    dispatch_once(conn, board="campaign-demo", spawn_fn=lambda *_, **__: None)
    asked = publications.ask_browser_step(home, "demo", PUBLISHER, card_id, "https://alternativeto.net/", "Tick the box")
    run_id = kanban_db.get_task(conn, card_id).current_run_id
    assert kanban_db.block_task(conn, card_id, reason=asked["block_card"]["reason"], kind="needs_input",
                                expected_run_id=run_id)
    return card_id


def _browser_lost_every_page(monkeypatch):
    from hermes_cli.oma_campaigns import directory_live

    def gone(*_):
        raise directory_live._TabGone(410, "The publisher's tab is no longer open.")

    monkeypatch.setattr(directory_live, "_tab", gone)
    monkeypatch.setattr(directory_live, "_closed", set())


def test_a_closed_page_is_opened_again_before_the_person_comes_and_asked_once(directory_campaign, monkeypatch):
    """The browser restarted: the publisher opens the page again, and the person's chat hears the question once."""
    from gateway.oma_alert_actions import _task
    from hermes_cli.oma_campaigns import browser_reopens
    from hermes_cli.oma_campaigns.directory_live import keep_asked_pages_open
    from hermes_cli.oma_workspace.attention import read_attention

    home, _ = directory_campaign
    _browser_lost_every_page(monkeypatch)

    def told():
        items, partial = read_attention(home, "blocker", for_notification=True)
        assert not partial
        return [item.key for item in items if item.key[1] == card_id]

    with connect_closing(board="campaign-demo") as conn:
        status = lambda: kanban_db.get_task(conn, card_id).status
        card_id = _ask_for_a_page(home, conn)
        first = told()
        for _ in range(browser_reopens.LIMIT):
            keep_asked_pages_open(home)
            assert status() == "blocked"  # a person who looks at the page has it opened again from their window first
            keep_asked_pages_open(home)
            assert status() == "ready" and told() == first
            keep_asked_pages_open(home)
            _ask_for_a_page(home, conn, card_id)
            assert told() == first
        assert {comment.author for comment in kanban_db.list_comments(conn, card_id)} == {browser_reopens.AUTHOR}
        # Nobody comes and the browser keeps closing: OMA stops spending runs on it.
        for _ in range(3):
            keep_asked_pages_open(home)
        assert status() == "blocked"
        # An answer to that one message still settles the question, and the next question is a new one.
        assert _task(home, {"key": first[0]}, "Ana", "comment", "Done.").message.startswith("▶️ Answered by Ana")
        assert status() == "ready" and told() == []
        _ask_for_a_page(home, conn, card_id)
        assert told() not in ([], first)


def test_a_closed_page_stays_with_the_person_while_the_card_could_not_run(directory_campaign, monkeypatch):
    """A card sent back to work in a paused campaign would leave Approvals and never come back."""
    from hermes_cli.oma_campaigns.directory_live import keep_asked_pages_open

    home, path = directory_campaign
    _browser_lost_every_page(monkeypatch)
    with connect_closing(board="campaign-demo") as conn:
        card_id = _ask_for_a_page(home, conn)
        atomic_config_write(path, {**read_mapping(path), "lifecycle_state": "paused"})
        for _ in range(3):
            keep_asked_pages_open(home)
        assert kanban_db.get_task(conn, card_id).status == "blocked"


def test_the_campaign_publisher_browses_with_its_own_camofox_profile_by_default(tmp_path):
    from hermes_cli.oma_campaigns.install import _configure_camofox

    (tmp_path / ".env").write_text("CAMOFOX_URL=http://127.0.0.1:9377\nCAMOFOX_API_KEY=fixture-key\n", encoding="utf-8")
    browsing = {"agent": {"enabled_toolsets": ["file", "browser"]}}
    configs = {"demo__publisher": browsing, "demo__worker": browsing,
               "demo__analyst": {"agent": {"enabled_toolsets": ["file", "camofox"]}},
               "other__publisher": {"agent": {"enabled_toolsets": ["browser"], "disabled_toolsets": ["camofox"]}}}
    credentials, skipped = _configure_camofox(tmp_path, configs)
    # Every role that browses gets Camofox, and it replaces the CDP browser (Chrome for Testing) entirely.
    assert set(credentials) == {"demo__publisher", "demo__worker", "demo__analyst"} and not skipped
    for role in ("demo__publisher", "demo__worker"):
        assert configs[role]["agent"]["enabled_toolsets"] == ["file", "camofox"]
        assert configs[role]["browser"]["camofox"]["user_id"] == f"oma-{role}"
    assert configs["demo__analyst"]["browser"]["camofox"]["user_id"] == "oma-demo__analyst"
    # A role that turned Camofox off keeps the CDP browser.
    assert configs["other__publisher"]["agent"]["enabled_toolsets"] == ["browser"]
    # Without Camofox credentials a role keeps (or gets back) the CDP browser.
    (tmp_path / ".env").write_text("", encoding="utf-8")
    bare = {"demo__writer": {"agent": {"enabled_toolsets": ["file", "camofox"]}}}
    _configure_camofox(tmp_path, bare)
    assert bare["demo__writer"]["agent"]["enabled_toolsets"] == ["file", "browser"]



def test_a_campaign_role_with_camofox_keeps_no_cdp_browser_through_a_sync():
    from hermes_cli.oma_campaigns.settings import enforce_toolset_baseline

    toolsets = lambda config: enforce_toolset_baseline(config, "demo__publisher")["agent"]["enabled_toolsets"]
    # The OMA floor normally adds `browser`; with Camofox it doesn't, and an old `browser` entry goes.
    assert "browser" not in toolsets({"agent": {"enabled_toolsets": ["file", "browser", "camofox"]}})
    assert "browser" in toolsets({"agent": {"enabled_toolsets": ["file"]}})
    # A role the person explicitly switched to a copy of their Chrome keeps it.
    real = {"agent": {"enabled_toolsets": ["camofox", "browser"]}, "browser": {"use_real_profile": True}}
    assert "browser" in toolsets(real)
    # A saved record that says `browser` doesn't take Camofox from a role that was installed with it.
    session = {"camofox": {"user_id": "oma-demo__publisher"}}
    installed = {"agent": {"enabled_toolsets": ["file", "browser"]}, "browser": session}
    assert {"browser", "camofox"} & set(toolsets(installed)) == {"camofox"}
    # Unless the role turned Camofox off, or browses in a copy of the person's Chrome.
    for change in ({"agent": {**installed["agent"], "disabled_toolsets": ["camofox"]}},
                   {"plugins": {"disabled": ["camofox"]}}, {"browser": {**session, "use_real_profile": True}}):
        assert {"browser", "camofox"} & set(toolsets({**installed, **change})) == {"browser"}


def test_a_publisher_asks_the_owner_before_it_resets_a_directory_password():
    from hermes_cli.oma_campaigns.publication_tasks import _web_launch_body, _web_listing_body

    for body in (_web_listing_body("p1", 1), _web_launch_body("p1", 1, "peerlist")):
        assert "never ask the site for a password reset on your own" in body
        # The owner is asked first; the reset itself comes only with their yes.
        assert body.index("`account_password`") < body.index("the owner said yes") < body.index("--mark reset")


def test_a_publisher_decides_about_mail_from_another_address_itself():
    from hermes_cli.oma_campaigns.launches import _listing_stage
    from hermes_cli.oma_campaigns.publication_tasks import NEXT_STEPS, _web_launch_body, _web_listing_body

    for body in (_web_listing_body("p1", 1), _web_launch_body("p1", 1, "peerlist")):
        assert "answers with `mails`" in body and "Never ask the owner about a mail" in body
    # No delivery stops on a mail any more; one that did before still waits for the owner's answer.
    assert "sender_mismatch" not in NEXT_STEPS
    assert _listing_stage("failed", None, {"error": "x", "next_step": "sender_mismatch"}, False) == "parked"


def test_the_owners_answer_about_a_mail_reaches_the_publisher_on_the_same_card(directory_campaign, monkeypatch):
    from hermes_cli.oma_campaigns import directory_web
    from hermes_cli.oma_workspace.server import WorkspaceError, campaign_publications

    home, _ = directory_campaign
    directory = "saasaitools-com"
    draft = {**DRAFT, "platform": directory, "target": {"id": "demo.example", "url": PRODUCT}}
    mailbox = draft["account"]["id"].lower()
    mail = {"from": "hello@saasgems.com", "received_at": 2051222400, "why": "other_sender"}
    publication_id = _prepare(home, draft)
    claim = publications.claim_publication(home, "demo", PUBLISHER, publication_id, 1)
    error = "OMA isn't sure who sent the mail from SaaS AI Tools."
    finish = lambda step: publications.finish_publication(home, "demo", PUBLISHER, publication_id, 1,
                                                          claim["claim_token"], {"error": error, "next_step": step})
    with pytest.raises(publications.PublicationError, match="next_step must be one of"):
        finish("sender_mismatch")
    block = finish("manual")["block_card"]
    # What the version before recorded: Approvals shows who sent the mail, when, and why it stayed closed.
    with publications.connect_campaign_data(home / "oma" / "campaigns" / "demo", write=True) as conn:
        conn.execute("UPDATE publications SET result = ? WHERE id = ?",
                     (json.dumps({"error": error, "next_step": "sender_mismatch", "mail": mail}), publication_id))
    with connect_closing(board="campaign-demo") as conn:
        run = kanban_db.get_task(conn, block["task_id"]).current_run_id
        assert kanban_db.block_task(conn, block["task_id"], kind=block["kind"], reason=block["reason"], expected_run_id=run)
    [listed] = publications.list_publications(home, "demo", id=publication_id)["publications"]
    answer = {"revision": 1, "approver": "owner", "result_digest": listed["result_digest"]}
    retry = lambda **fields: campaign_publications(home / "oma", "demo", publication_id=publication_id, operation="retry",
                                                   request={**answer, **fields})
    with pytest.raises(WorkspaceError, match="not waiting for an answer"):
        retry(mail="maybe")
    assert retry(mail="open")["status"] == "approved"
    with connect_closing(board="campaign-demo") as conn:
        assert kanban_db.get_task(conn, block["task_id"]).status in ("ready", "todo")
        assert "hello@saasgems.com is real" in kanban_db.list_comments(conn, block["task_id"])[-1].body
    with directory_web._locked_accounts(home) as accounts:
        assert accounts[f"mail:{directory}:{mailbox}"]["real"] == {"from": mail["from"], "received_at": mail["received_at"]}


def test_the_owner_chooses_once_how_badge_directories_go(directory_campaign):
    from hermes_cli.oma_campaigns import directory_existing
    from hermes_cli.oma_campaigns.connection_state import selected_ids

    home, _ = directory_campaign
    # Nothing chosen and GitHub not connected: badge directories wait, as before the choice existed.
    assert publications.campaign_badge_route(home, "demo") == "wait"
    # Choosing GitHub puts it in the campaign's tools, so Connections ask for it before the badge pull request.
    saved = publications.set_badge_directories(home, "demo", "github")
    assert saved["github_added"] and saved["route"] == "wait"
    _, config = publications._campaign(home, "demo")
    assert config["badge_directories"] == "github" and selected_ids(config) == ["toolfound-mcp", "gmail", "github"]
    assert not publications.set_badge_directories(home, "demo", "github")["github_added"]
    assert publications.badge_route({**config, "integration_connections": {"composio": {
        "source": "composio", "integrations": ["toolfound-mcp", "gmail", "github"]}}}) == "github"
    assert publications.set_badge_directories(home, "demo", "owner")["route"] == "owner"
    with pytest.raises(publications.PublicationError, match="github, owner or skip"):
        publications.set_badge_directories(home, "demo", "sometimes")

    # The catalog can be wrong: the form read records the badge rule it found, and says what to do next.
    found = directory_existing.badge(home, "demo", "launched-tools", rule="Free once its badge is in the site's HTML",
                                     route="owner")
    assert found["badge"] and found["route"] == "owner" and "`content.code`" in found["next"]
    assert "OMA closes" in directory_existing.badge(home, "demo", "launched-tools", rule="x", route="skip")["next"]
    # A later existing-listing answer keeps the badge rule.
    directory_existing.record(home, "demo", "launched-tools", listed=False)
    assert directory_existing.load(home, "demo")["launched-tools"]["badge"] is True
    with pytest.raises(directory_existing.ExistingListingError, match="one short line"):
        directory_existing.badge(home, "demo", "launched-tools", rule=" ", route="owner")


def test_the_badge_code_the_owner_adds_rides_on_the_listing_not_in_its_text(directory_campaign):
    from hermes_cli.oma_campaigns.launches import _listing_stage
    from hermes_cli.oma_campaigns.publication_tasks import FINAL_STEPS, NEXT_STEPS, _web_listing_body

    home, _ = directory_campaign
    badge = {"label": "presenton.ai footer", "code": '<a href="https://toolhub.example/t/demo">Featured on Toolhub</a>'}
    saved = publications.save_publication(home, "demo", AUTHOR, {
        **DRAFT, "platform": "tracxn-com", "content": {**DRAFT["content"], "code": [badge]}})
    assert saved["content"]["code"] == [badge]
    # Only a directory listing carries code for the owner's site.
    post = {"kind": "post", "platform": "linkedin", "account": {"id": "brand"},
            "content": {"text": "Hello", "code": [badge]}}
    with pytest.raises(publications.PublicationError):
        publications.save_publication(home, "demo", AUTHOR, post)

    # Each choice tells the publisher what to do when a badge turns up; a draft with code is checked before submit.
    owner, github, wait = (_web_listing_body("p1", 1, badges=route) for route in ("owner", "github", "wait"))
    for body in (owner, github, wait):
        assert "`next_step` `add_badge`" in body and "served HTML" in body
    assert "`next_step` `revise`" in owner and "pull-request" not in owner
    assert "`pull-request` publication" in github and "--place <any|footer|homepage>" in github
    assert "`next_step` `badge_only`" in wait and "directory-existing badge" in wait
    # The owner adds the badge and tries again; a badge directory OMA can't place yet is skipped for now.
    assert "add_badge" in NEXT_STEPS and "add_badge" not in FINAL_STEPS and "badge_only" in FINAL_STEPS
    assert _listing_stage("failed", None, {"error": "x", "next_step": "add_badge"}, False) == "parked"
    assert _listing_stage("failed", None, {"error": "x", "next_step": "badge_only"}, False) == "skipped"


def test_a_badge_goes_only_where_it_is_worth_it_and_three_at_most_on_every_page(directory_campaign, monkeypatch):
    from hermes_cli.oma_campaigns import directory_catalog, directory_existing
    from hermes_cli.oma_campaigns.lifecycle import set_mode

    home, _ = directory_campaign
    for number in range(7):
        directory_catalog.add_directory(f"https://badge{number}.site/", domain_rating=60)
    directory_catalog.add_directory("https://tiny.site/", domain_rating=12)

    def badge(name, place=None, **options):
        return directory_existing.badge(home, "demo", f"{name}-site", rule="Its badge", place=place,
                                        **{"route": "github", **options})

    tiny = badge("tiny")
    assert tiny["skipped"] == "badge_not_worth" and "with no badge; OMA closes" in tiny["next"]
    for number, place in enumerate(("footer", "homepage", "footer")):
        assert "skipped" not in badge(f"badge{number}", place)
    # Saving a listed directory keeps its badge and place, so it still counts.
    directory_existing.record(home, "demo", "badge0-site", listed=True, url="https://badge0.site/t/demo")
    assert badge("badge3", "footer")["skipped"] == "badge_place"
    assert "skipped" not in badge("badge4", "any")
    # The owner adds the badges themselves: their limit is kept read by read, and a higher one opens the rest again.
    assert badge("badge5", "any", route="owner", limit=4)["skipped"] == "badge_limit"
    # A listing that failed for good gives its place back, as in shortlist.py.
    monkeypatch.setattr("hermes_cli.oma_campaigns.launches.campaign_listings",
                        lambda *_: [{"directory": "badge1-site", "stage": "failed"}])
    assert "skipped" not in badge("badge6", "footer", route="owner", limit=4)
    # The freed footer place went to badge6, so badge3 stays out until another one is given up; then it opens by itself.
    assert directory_existing.reopen_badges(home, "demo", route="github", limit=4) == ["badge5-site"]
    monkeypatch.setattr("hermes_cli.oma_campaigns.launches.campaign_listings",
                        lambda *_: [{"directory": f"badge{n}-site", "stage": "failed"} for n in (1, 2)])
    assert directory_existing.reopen_badges(home, "demo", route="github", limit=4) == ["badge3-site"]
    opened = directory_existing.load(home, "demo")["badge3-site"]
    assert opened["badge"] and opened["badge_place"] == "footer" and "skipped" not in opened
    assert badge("badge5", "any", route="owner", limit=1)["skipped"] == "badge_limit"
    # A listing that only found the badge still waits for it, and only a directory's latest listing counts.
    stages = [("badge0", "skipped", "badge_only"), ("badge6", "failed", None), ("badge6", "live", None)]
    monkeypatch.setattr("hermes_cli.oma_campaigns.launches.campaign_listings", lambda *_: [
        {"directory": f"{name}-site", "stage": stage, "next_step": step} for name, stage, step in stages])
    assert directory_existing._badges_given_up(home, "demo") == set()
    # A directory with a route of its own is judged by its catalog row under either name.
    routed = directory_existing.badge(home, "demo", "curlship", rule="Its badge", route="github")
    assert routed.get("detail") != "its Domain Rating is not known"
    with pytest.raises(ValueError, match="any, footer, homepage"):
        badge("badge5", "sidebar")
    from hermes_cli.oma_campaigns.lifecycle import set_lifecycle

    set_lifecycle(home, "demo", "paused")
    set_mode(home, "demo", "approve", {"badge_limit": 12})
    assert publications.badge_limit(publications._campaign(home, "demo")[1]) == 12
    records = directory_existing.load(home, "demo")
    assert "skipped" not in records["badge5-site"] and records["badge5-site"]["badge"]


def test_a_badge_card_goes_on_to_its_pull_request_unless_the_badge_is_refused():
    from hermes_cli.oma_campaigns.publication_tasks import _badge_guidance

    # The form read's `next` says "End the read here" for every GitHub badge, so the card goes by `skipped` instead.
    for route in ("github", "owner"):
        words = _badge_guidance("save-command", "tools", route)
        assert "when the answer has `skipped`" in words and "says to end the read" not in words
    assert "Otherwise go on here, whatever its `next` says" in _badge_guidance("save-command", "tools", "github")
    # In the listings play a card never opens a pull request of its own: the badges go together, up to the owner's limit.
    connected = {"integrations": ["github"], "integration_connections": {"composio": {"source": "composio", "integrations": ["github"]}}}
    assert publications._card_badges({**connected, "play": "directory-listings"}) == "batch"
    assert publications._card_badges({**connected, "play": "product-hunt-launch", "id": "directory-listings-2"}) == "github"
    assert publications._card_badges({**connected, "id": "directory-listings-2"}) == "batch"
    assert publications._card_badges({"play": "directory-listings"}) == "wait"
    batch = _badge_guidance("save-command", "tools", "batch")
    assert "when it is there, submit" in batch and "`badge_only`" in batch and "save-command save" not in batch
    assert batch.index("directory-existing badge") < batch.index("when it is there, submit") < batch.index("<the exact badge code>")


def test_searches_for_more_directories_are_kept_for_the_next_one(directory_campaign):
    from hermes_cli.oma_campaigns import directory_desk

    home, path = directory_campaign
    first = directory_desk.save_search(home, "demo", "web", [" invoicing directory "], 4)
    assert first["queries"] == ["invoicing directory"]
    directory_desk.save_search(home, "demo", "github-lists", ["awesome invoicing"], 0)
    assert [(row["way"], row["added"]) for row in directory_desk.searches(path.parent)] == [("web", 4), ("github-lists", 0)]
    for way, queries, added in (("luck", ["a"], 0), ("web", [], 0), ("web", ["a\nb"], 0), ("web", ["a"], -1)):
        with pytest.raises(ValueError):
            directory_desk.save_search(home, "demo", way, queries, added)
    (path.parent / directory_desk.DESK).write_text("broken")
    assert directory_desk.searches(path.parent) == []


def test_a_github_list_is_a_directory_of_its_own_sent_as_a_pull_request(directory_campaign):
    from hermes_cli.oma_campaigns import directory_accounts, directory_catalog
    from hermes_cli.oma_campaigns.publication_tasks import _task_body

    one = directory_catalog.add_directory("https://github.com/Acme/Awesome-Tools/blob/main/README.md", domain_rating=96, cost="free")
    two = directory_catalog.add_directory("https://www.github.com/acme/awesome-saas.git", name="Awesome SaaS", cost="free")
    assert (one["id"], one["name"]) == ("github-acme--awesome-tools", "Acme/Awesome-Tools")
    assert one["website"] == one["submission_url"] == "https://github.com/Acme/Awesome-Tools"
    assert one["domain_rating"] is None and two["id"] == "github-acme--awesome-saas"
    for url in ("https://github.com/", "https://github.com/acme", "https://github.com/acme/..", "https://github.com/topics/awesome",
                "https://github.com/orgs/acme/repositories"):
        with pytest.raises(ValueError, match="repository"):
            directory_catalog.add_directory(url)
    assert {row["id"] for row in directory_catalog.match_directories(niche="Added by a campaign")} >= {one["id"], two["id"]}
    # A list saved under an earlier ID keeps it: adding it again never makes a second directory of it.
    path = directory_catalog._added_path()
    saved = json.loads(path.read_text())
    saved["github-acme-old-list"] = {**one, "id": "github-acme-old-list", "website": "https://github.com/acme/old-list"}
    path.write_text(json.dumps(saved))
    assert directory_catalog.add_directory("https://github.com/Acme/Old-List")["id"] == "github-acme-old-list"
    # Two repositories whose names read the same in an ID stay two lists, however often they are added.
    dotted, dashed = ([directory_catalog.add_directory(f"https://github.com/acme/{name}")["id"] for _ in range(2)]
                      for name in ("a.b", "a-b"))
    assert len(set(dotted)) == len(set(dashed)) == 1 and dotted[0] != dashed[0]
    # There is no account to keep and no form to fill: its card opens one pull request from a fork.
    assert not directory_accounts.supports_account(one["id"])
    body = _task_body("a" * 32, 1, directory_listing=True, web_listing=True, listing_platform=one["id"])
    assert "fork the repository" in body and "never open a second pull request" in body and "directory-account" not in body
    other = directory_catalog.add_directory("https://newtools.site/")
    assert directory_accounts.supports_account(other["id"]) and "submits_by" not in other
    assert "directory-account" in _task_body("a" * 32, 1, directory_listing=True, web_listing=True, listing_platform=other["id"])
