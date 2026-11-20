# Assembling and installing the Claude Bridge `.pts` (Packet Tracer 9.0.1)

`.pts` files are encrypted, so they are produced with PT's own Script Module editor from the
sources in `extension/`. Verified on PT 9.0.1.0858, 2026-11-20 (Task 1).

## Build

1. **Extensions > Scripting > Configure PT Script Modules > New.** The editor opens with tabs
   *Info, General, Script Engine, Custom Interfaces, Data Store*.
2. **General**
   - Name: `Claude Bridge` (test build: `Claude Bridge (test)`)
   - ID: `net.aiba.claudebridge` (test build: `net.aiba.claudebridge.test`)
   - Version, Author: fill in.
   - **Startup:** `On Startup`.
   - Leave "Prevent this script module from being removed or stopped" unchecked.
   - **Security** (least privilege): check `Application`, `Change User Interface`,
     `Miscellaneous UI`, `IPC`, `Get Network Info`, `Change Network Info`, `Simulation`.
     Leave `Activity`, `Multiuser`, `User Preferences`, `File Operations` unchecked
     (File Operations = access to the real disk; not needed).
3. **Script Engine > Import:** `extension/main.js` only. (Since runtime 0.2.0 the `ptb` runtime
   is not part of the `.pts`: the MCP server installs it into PT on connect, so runtime changes
   never need a rebuild.)
4. **Custom Interfaces > Import** (one file per click): `extension/interface/index.html`,
   `extension/interface/interface.js`.
5. **Info > Export:** save to `extension/dist/<name>.pts`.
6. Close the editor. PT warns that unsaved changes are lost: answer **Yes** (the export already saved them).

## Install

1. **Configure PT Script Modules > Add** → pick the exported `.pts`.
2. Select it in the list and press **Start** (an added module is stopped until started).
3. PT may warn "Some scripts in this file were saved in an earlier version of Cisco Packet
   Tracer… script module with ID net.aiba.claudebridge…": harmless, press **OK**.
4. **Extensions > Claude Bridge** opens the window. Paste the bridge token, press **Enter**.
   Status must read **Connected**.
5. Close Builder's code editor window if it is open: two polling windows would split the jobs.

## Update

Only needed when `extension/main.js` or `extension/interface/*` change (not for runtime changes).
**Configure PT Script Modules > Edit** on the module; in each tab select the old copy of a changed
file and press **-** to remove it, **Import** the new one (in Script Engine also remove a leftover
`runtime.js`), bump the Version in General, **Info > Export** over the old `.pts`, then
**Stop** and **Start** the module. The bridge token is kept.

## Remove

**Configure PT Script Modules >** select it **> Remove**.
