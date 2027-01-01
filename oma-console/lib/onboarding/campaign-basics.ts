/**
 * What a campaign does, in one plain line, and the apps it works with, for the card the owner picks it from. The line the
 * agent writes says why the campaign suits the brand, in the words of its research, and an idea names no tools yet.
 */

import type { ToolIntegration } from "@/lib/server/agent/agent-workspace";

export type CampaignApp = Pick<ToolIntegration, "id" | "name" | "composio">;

const app = (id: string, name: string, composio: string | null = null): CampaignApp => ({ id, name, composio });
const [github, instagram, linkedin, reddit, tiktok, wordpress, x, youtube] = [
  app("github", "GitHub"), app("instagram", "Instagram"), app("linkedin", "LinkedIn"), app("reddit", "Reddit"),
  app("tiktok", "TikTok"), app("wordpress", "WordPress"), app("x", "X"), app("youtube", "YouTube"),
];
const searchConsole = app("google-search-console", "Search Console", "google_search_console");

/** `places`: the apps are where it posts, so a campaign that says where, such as "Reddit Replies", shows only that. */
type Basics = { does: string; apps: CampaignApp[]; places?: true };

/** By the play a campaign follows, whose ID is the campaign's too. */
const plays: Record<string, Basics> = {
  "buying-intent-listening": {
    does: "Finds people asking for a product like yours and writes them a helpful reply.",
    apps: [reddit, app("hacker-news", "Hacker News", "hackernews"), x], places: true,
  },
  clips: { does: "Cuts the best moments of your long videos into short clips and posts them.", apps: [youtube, instagram, linkedin], places: true },
  "directory-listings": {
    does: "Puts your product on free directories and checks that each listing is live.", apps: [app("gmail", "Gmail", "gmail"), github],
  },
  "founder-posts": { does: "Writes posts in your voice, publishes them and answers the comments.", apps: [linkedin, x], places: true },
  "product-hunt-launch": {
    does: "Makes your launch page, pictures and film, then runs launch day with you.",
    apps: [app("product-hunt-mcp", "Product Hunt", "product_hunt_mcp"), youtube],
  },
  "product-social": { does: "Makes short videos and pictures of what you sell and posts them.", apps: [instagram, youtube, tiktok], places: true },
  "seo-blog-engine": { does: "Writes articles on what your buyers search for and puts them on your blog.", apps: [wordpress, github, searchConsole] },
  "technical-seo-sweep": { does: "Finds what keeps your pages out of Google, then fixes it.", apps: [searchConsole, github, wordpress] },
  tutorials: { does: "Records short tutorials of your real product and writes a guide for each.", apps: [youtube] },
  ugc: { does: "Makes short videos of someone showing your product and posts them.", apps: [instagram, youtube, tiktok], places: true },
};

/** A campaign without a play here, such as one the owner asked for, keeps its own line, and the tools its own plan names. */
export function campaignBasics({ id, name, description, tools = [] }: {
  id: string; name: string; description: string; tools?: CampaignApp[];
}): Pick<Basics, "does" | "apps"> {
  // A second campaign of a play has a number after its ID, as `campaign_play` in oma-agent reads it.
  const play = plays[id] ?? plays[id.replace(/-\d+$/, "")];
  if (!play) return { does: description, apps: tools };
  if (!play.places) return play;
  const [inName, inLine] = [name, description].map((text) => play.apps.filter((each) => new RegExp(`\\b${each.name}\\b`).test(text)));
  return { does: play.does, apps: inName.length ? inName : inLine.length ? inLine : play.apps };
}
