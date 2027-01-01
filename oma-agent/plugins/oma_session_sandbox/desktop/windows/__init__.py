"""The session sandbox of OMA Desktop on Windows: an AppContainer for each session, and PowerShell 7 in place of Bash.

* ``appcontainer.py`` - what Windows itself has for this: containers, rights, job objects, a drive letter
* ``launcher.py``, ``backend.py``, ``box.py`` - the counterparts of the files with these names one folder up
* ``place.py``        - which folders a session may use, and the names it sees them under
* ``commands.py``     - starts every program of a session in its container, and ends it with all it started
* ``way.py``          - the only way out of a session, through two pipes
* ``files.py``        - the files of a session, for the agent's file tools
* ``session/``        - what runs in the container: ``inside.py`` is the other end of the way out, ``files.py`` of the files
* ``preload/``        - makes Python's temporary folders work there
"""
