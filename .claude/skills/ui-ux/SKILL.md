---
name: ui-ux
description: Improve the Forex AI Analyzer black-and-gold mobile-first interface, accessibility, iPhone layout, chart, navigation, and truthful loading/error states.
---

# Mobile UI / UX
Read CLAUDE.md. Inspect current index.html and existing tests/ui scripts. Preserve the black/gold visual style and existing features, including Volume Profile and bottom navigation.
- Verify 375/390/430px mobile and desktop, safe-area padding, scroll/keyboard behavior, readable contrast, focus/touch targets, no overflow, and chart performance.
- Keep data source, freshness, market closed, loading, unavailable and provisional states distinguishable. Show no invented confidence, news, levels or volume. Escape all provider/user text. Don't change signal calculation for visual reasons.
- Test navigation, chart controls, calendar timezones, login/admin boundaries and offline/error states using fake backend fixtures. Keep current CI scenario counts in sync if tests legitimately change.
- Chromium mobile emulation is not real Safari; use WebKit or real iPhone only if actually available and report which was used.
For requested fixes use a task branch and minimal diff. Report screenshots only when actually captured, widths/browsers tested, failures and PR. No production deploy.
