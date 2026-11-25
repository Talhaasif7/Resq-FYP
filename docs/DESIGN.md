# ResQ visual design

The ResQ Pulse design uses warm ivory, charcoal, electric lime and lavender. Large editorial typography, a layered geographic hero, asymmetric feature cards and pill actions give the landing page a distinct composition. Every workspace route carries the same palette into a charcoal page banner, lime navigation and violet tools. Account forms use matching charcoal story panels and shared form cards. Green identifies reviewed or connected states; amber communicates caution, and coral red identifies critical incidents and emergency actions. Text and icons accompany each status so colour is never the only signal.

## Shared system

- `Frontend/src/styles/tokens.css` defines semantic light and dark theme colours. Components derive borders, backgrounds and focus rings from these tokens.
- `workspace.css` styles the shared shell, incident cards, metrics, map preview and status indicators.
- `tools.css` covers report forms, analysis, voice controls and emergency dialogs.
- `landing.css` defines the landing page, `pages.css` covers shared workspace pages, and `account.css` owns all four authentication flows. Each owns its corresponding responsive rules.
- `responsive.css` adapts the underlying workspace shell. All styles use the same CSS layer to preserve cascade order through Tailwind compilation, including reduced-motion and forced-colour rules.
- `motion.css`, `contexts/MotionContext.tsx` and `components/motion/Reveal.tsx` provide the shared animation system and device reduced-motion handling.

`PageIntro`, `OrbitArtwork`, `StateCard`, `Brand` and `SiteFooter` in `components/layout` provide the reusable visual components. The dashboard, shelter directory, safety guide, profile, volunteer queue, authentication flows and 404 page share these conventions. Every page has the same footer with the safety-guide link. Private pages retain their authentication and role boundaries.

The typography uses a locally served Manrope variable font with system Urdu fallbacks. Layouts use logical properties and document-level language/direction. Navigation becomes a floating bottom bar on smaller screens; emergency help remains available in the header. Form inputs retain readable sizing and visible focus states. Preview maps remain explicitly schematic, and sample incidents remain labelled.

## Animation and interaction

The landing scene includes gently floating sample cards, orbiting decorations, signal rings, a drifting background and pointer-driven map tilt. Sections reveal as they enter the viewport, and the bilingual illustration has an animated waveform. Every route has a finite entrance transition and animated decorative orbit artwork. Shelter and review cards reveal in a restrained sequence, profile artwork has a rotating accent, and FAQ answers reveal on expansion. Dashboard metric entrances are short and finite; operational incident markers and alert text do not float or pulse.

Motion uses CSS transforms and opacity without a new animation dependency. Pointer updates use a cancellable animation frame rather than React renders. The hero pauses its loops outside the viewport, and all animation pauses when the document is hidden. Animations follow the device reduced-motion preference automatically, including changes made while a page is open. The in-app motion button and its saved pause preference have been removed. Reduced-motion views show every section immediately, and keyboard focus reveals a section before interaction.

## Asset attribution

- [Manrope](https://github.com/sharanda/manrope), by Mikhail Sharanda and contributors, is distributed under the SIL Open Font License 1.1 through `@fontsource-variable/manrope`. Its license is included in `Frontend/public/licenses/Manrope-OFL.txt` and is copied to production builds. Fonts are served locally without a Google Fonts request.
- The SVG geographic outlines are derived from [Natural Earth 1:110m countries](https://github.com/nvkelso/natural-earth-vector/blob/master/geojson/ne_110m_admin_0_countries.geojson), public-domain cartographic data. The extracted paths and projection live in `Frontend/src/data/mapGeography.ts`. These generalized outlines and the decorative river line are for orientation only, not navigation or territorial interpretation.
- Interface icons use the existing Lucide React package and its ISC license.

Automated contrast and accessibility checks cover representative English, Urdu, light, dark and mobile screens. These checks supplement manual visual review; they do not certify complete WCAG conformance or replace real-device and screen-reader testing.
