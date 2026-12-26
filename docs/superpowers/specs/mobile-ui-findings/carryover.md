# Carry-overs from the phone port's final review (2026-12-26), for the mobile UI plan
- A typed draft is cleared before the backend confirms it got the message; if the socket died unnoticed (up to 20 s watchdog), the text is lost. Keep the draft until the send is acknowledged.
- The input placeholder ("Start messages with '@' to do an action") never mentions `~`; phones have no hover hints, so put both in visible text.
- Minor, optional: `[render]` marker leaks into a few other agents' prompts; an `@` turn may run an unused scene-analysis call (same as the live deploy).
