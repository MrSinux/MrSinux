# Decisions

The choices behind this profile, and what each one cost.
Each entry is short on purpose: the context, the decision, and the consequence.

### 1. Three generated pictures instead of badges and stat cards
**Context.** Most profiles use the same badge walls and stat widgets, so they look alike.\
**Decision.** Three pictures: a thesis card, a build log of what has shipped, and an annual report with a few key figures. Each comes in light and dark.\
**Consequence.** The profile reads like a short report. Changing it means running a renderer instead of editing markdown by hand.

### 2. Text drawn as glyph outlines
**Context.** An SVG shown as an image on GitHub can't load web fonts or run scripts, so normal SVG text falls back to whatever font the viewer has.\
**Decision.** `render.py` shapes every line with HarfBuzz and writes each glyph once as an SVG path, then places it with `<use>`. The fonts are Instrument Serif, Inter and JetBrains Mono (all OFL), cut down to Latin.\
**Consequence.** The type looks the same on every device. The files are larger than plain text, and the text in the pictures can't be selected or searched.

### 3. Motion with CSS only
**Context.** Scripts never run in README images, but CSS animations inside an SVG do.\
**Decision.** Short entrance and line-drawing animations in CSS, switched off for viewers who ask for reduced motion.\
**Consequence.** A little life on first view, and nothing that can break.

### 4. Refreshed by a weekly Action that commits only on change
**Context.** New public repos should appear on the profile without anyone editing it.\
**Decision.** An Action runs every Monday at 09:17 MYT, on demand, and whenever its own files change (`profile.json`, the renderer, the fonts). It reads the public repos through the GitHub API, redraws everything, and commits as github-actions[bot] only if a picture or the README changed.\
**Consequence.** The history stays clean: a quiet week adds no commit. The render on Linux matches the local one byte for byte, so a run with no news changes nothing.

### 5. Shipped work and the next build, no roadmap
**Context.** A public 12-month plan goes stale and commits to dates in public.\
**Decision.** The profile shows only what has shipped and one line for the build in progress.\
**Consequence.** Everything on it is true on the day it's read. Plans stay private.

### 6. Words live in `profile.json`
**Context.** Copy changes more often than layout.\
**Decision.** Names, the thesis, the intro, links, per-repo blurbs and the "next" line sit in `profile.json`; `render.py` holds only layout.\
**Consequence.** A wording change is a one-file edit and a push; the Action redraws the rest.
