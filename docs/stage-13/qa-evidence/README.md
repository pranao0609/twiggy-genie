# Stage 13 QA Evidence

All 10 screenshots below were captured from the live Twiggy Genie application (`http://localhost:3000` + `http://127.0.0.1:8000`) via Google Chrome during the 2026-12-23 interactive QA pass (11/11 steps passed, zero failed network requests):

- `landing_desktop.png` — Landing page (`1440×900`)
- `profile_default_address.png` — Profile page with `Work` set as Default address (persisted across reload)
- `restaurants_discovery.png` — Restaurant discovery page with filters & pagination
- `restaurant_menu_r076.png` — `R076: Tiffin Express 76` menu with dietary/spice/allergen badges
- `genie_desktop.png` — Genie chat (`1440×900`) showing clickable restaurant/dish candidates
- `cart.png` — Backend-synchronized cart (`Veg Dum Biryani` ×3 = `₹684`)
- `order_preview.png` — Order preview with explicit confirmation control
- `order_tracking.png` — Order tracking page (`PLACED`, progress bar, total breakdown, timeline, address snapshot)
- `orders_history.png` — Order history page
- `genie_mobile.png` — Genie chat on mobile (`390×844`)

See `../STAGE_13_FINAL_QA_REPORT.md` for full results and minor UI polish notes.
