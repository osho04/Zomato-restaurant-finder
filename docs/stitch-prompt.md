Design a dark-theme, component-based web app called "Table Finder": an AI restaurant recommender for Bangalore. The user sets food preferences and gets a ranked shortlist of 5 restaurants, each with a short AI-written reason it fits. Desktop first (1440px), with a responsive mobile version (390px).

STYLE
- Dark, warm and appetising, modern food-app feel. Not neon, not glassmorphism-heavy.
- Background #0F0F12, surfaces #17171C, raised surfaces #1F1F26, borders #2A2A33.
- Text: primary #F4F4F5, secondary #A1A1AA, muted #71717A.
- Accent: tomato red #E23744 (primary buttons, rank #1 highlight, active states), hover #F04D59.
- Rating colours: green #22C55E (4.0+), amber #F59E0B (3.0–3.9), red #EF4444 (below 3.0), neutral grey for "New".
- Font: Inter (or similar sans). H1 40px bold, H3 20px semibold, body 15px, captions 13px.
- 8px spacing grid, 12–16px corner radius on cards, 999px on chips and pills. Subtle 1px borders over heavy shadows. Visible focus rings (accent colour, 2px) and WCAG AA contrast.
- No Zomato logo, name or brand marks.

LAYOUT
Two columns on desktop: a fixed left sidebar (360px) with the preferences form, and a main content area on the right. On mobile the form becomes a collapsible top sheet or a "Filters" button that opens a bottom drawer.

COMPONENTS (design each as a reusable component, with its states)
1. Hero header: headline "Find your next favourite table", with "favourite table" in the accent colour. Under it, a muted note: "Covers restaurants in Bangalore. Data from a static Zomato dataset snapshot."
2. Sidebar preferences form, titled "Your preferences" with the subtitle "Tell us what you fancy.":
   - Neighbourhood: searchable dropdown (e.g. Koramangala, Indiranagar, BTM).
   - Budget for two: 3-option segmented control (Low / Medium / High), with ranges under it: "Low: up to ₹300", "Medium: ₹301–600", "High: over ₹600".
   - Cuisines: multi-select with removable chips. Placeholder "Any cuisine".
   - Minimum rating: slider from 0.0 to 5.0 in 0.1 steps, showing the value. 0.0 means any rating.
   - Nice to have: multi-select pills: Family-friendly, Quick service, Outdoor seating, Good for groups, Great desserts.
   - Anything else?: text input, placeholder "e.g. quiet, good for a date", with a character counter.
   - Toggle: "Include new / unrated places".
   - Full-width primary button "Get recommendations", with default, hover, disabled and loading states.
3. Welcome / empty state (before the first search):
   - A row of 3 stat tiles: "12,000+ restaurants", "90 neighbourhoods", "100+ cuisines".
   - A row of 3 step tiles: "1. Set your filters: Pick a neighbourhood, budget, cuisines and rating." "2. Add your wishes: Say what matters: family-friendly, quiet, quick." "3. Get your shortlist: Top picks, each with a reason it fits you."
   - A call-to-action strip: "Choose your preferences, then select Get recommendations."
4. Results header: "Top picks in Koramangala", plus a row of read-only chips summarising the search (e.g. "Medium budget", "North Indian, Chinese", "Rated 4.0+", "“quiet, family-friendly”").
5. Notice banners (one component, 4 variants, each with an icon):
   - Info: "Minimum rating lowered from 4.5 to 4.0" (filters were relaxed).
   - Warning: "AI explanations unavailable right now. Picks are ranked by rating."
   - Empty: "No matches this time. Try another neighbourhood or budget, or remove the cuisine or rating filter." followed by "Popular neighbourhoods: …"
   - Error: "Something went wrong, please try again."
6. AI summary panel: a highlighted box labelled "SUMMARY" with 1–2 sentences of overview text.
7. Restaurant recommendation card (the key component):
   - Top-left: a circular rank badge (1–5). Rank 1 gets an accent border or glow and a "Top pick" label.
   - Restaurant name (H3), and below it "📍 Koramangala 5th Block · 123, 80 Feet Road" in secondary text.
   - Top-right: a rating badge, e.g. "★ 4.3" with "1,245 votes" under it, coloured by rating tier. Unrated variant: "New" / "no rating yet".
   - A row of cuisine chips.
   - Explanation block labelled "WHY IT FITS" (or "AT A GLANCE" when there's no AI text), with 2–3 sentences in a slightly raised inset.
   - Optional muted note: "Not AI-explained: added from the rating ranking."
   - Footer: cost "₹800 for two" (or "Cost not listed"), plus small tags "Table booking" and "Online order".
   - Show these variants: top pick, standard, unrated, no AI explanation, and missing cost.
8. Loading state: skeleton cards with a shimmer, and the text "Finding the best spots…".
9. Setup error state: a "The restaurant data isn't ready" message with a copyable code block "python scripts/build_data.py".

SCREENS TO PRODUCE
A. Desktop welcome state (form + empty state).
B. Desktop results: summary panel, one info banner, and 5 cards (rank 1 highlighted, one unrated card).
C. Desktop loading state.
D. Desktop no-results state.
E. Mobile results with the filter drawer closed, and mobile with the drawer open.

Use realistic Bangalore sample data (restaurant names, areas, North Indian / South Indian / Chinese / Cafe cuisines, ₹ prices). Keep the component hierarchy clean and consistently named (Sidebar, PreferenceForm, SegmentedControl, Chip, Pill, RatingBadge, RankBadge, RestaurantCard, NoticeBanner, SummaryPanel, StatTile, SkeletonCard) so it can be exported to code.
