"""The session sandbox of OMA Desktop: the same rules as the container, without Docker.

It is used only with ``OMA_SANDBOX_BACKEND=desktop``. The broker, its passes and its list of folders are the same.

* ``provider.py``, ``launcher.py``, ``backend.py`` - the counterparts of the Docker files with these names, on top of them
* ``settings.py``  - what the app tells the launcher
* ``box.py``       - one session: its home and temp folder, its rules, its environment, its end
* ``gate.py``      - the only way out of a session: two ports of its own, served by this process
* ``channel.py``   - has the commands of a session started and ended in its sandbox
* ``session/``     - what runs in the sandbox: ``inside.py`` starts every command there, so they all are in one sandbox,
  ``client.py`` is ``hermes`` and ``oma``. ``programs.py`` also works outside: it knows which programs are OMA's own, and it
  is the only place that ends any; ``table.py`` is what the system says about programs
* ``saved.py``     - that record as OMA's own process sees it, also for after a crash
* ``records.py``   - a file for each running command, for the app and the limits
* ``system.py``    - what an operating system has to offer; ``seatbelt.py`` and ``seatbelt.mjs`` do it on a Mac
* ``windows/``     - the sandbox on Windows, where most of this works in another way
"""
