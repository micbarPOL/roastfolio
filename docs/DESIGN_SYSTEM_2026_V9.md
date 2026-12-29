# Roastfolio 2026 Design System Architecture
**Version**: 9.1.0 (v9.0 Adaptive UX, Motion, Glassmorphic Islands 2.0, Empty States & LLM Code Spec + Decision Log, Screen Registry & Consistency Contract)  
**Target Architecture**: Single-Page App (SPA) / PWA / Web-First Fintech  
**Design Philosophy**: Dark-First & Light-Adaptive, Containerless Tonal Elevation, High-Density Data Precision, Adaptive Hybrid UX, Sarcastic Fintech Personality.

---

## 1. System Overview & Core Philosophy

The Roastfolio 2026 Design System is built for AI-driven development and precision engineering. It bridges high-end financial analytics (Revolut, Bloomberg, Linear) with behavioral gamification and dark humor.

### 1.1 Key Architectural Principles:
1. **Adaptive Hybrid UX Architecture**: One codebase, one set of tokens, and unified application state, but **context-adapted layout patterns** for Desktop (multi-column, high density, mouse/keyboard) and Mobile (1-column stack, thumb-zone bottom navigation, touch targets ≥ 44px).
2. **Progressive Disclosure (3-Tier Information Flow)**: Information is revealed on demand across 3 layers:
   - *Tier 1 (Hero State)*: At-a-glance status answering "How am I doing today?" in < 2 seconds.
   - *Tier 2 (In-Place Context)*: Expanding cards in grid or multi-region benchmark matrix on demand without leaving context.
   - *Tier 3 (Deep Action Flow)*: Task-focused sheets (Bottom Sheets / Modals) for trade execution, sprawozdania finansowe, or Coping Diary audits.
3. **Containerless / Frameless Tonal Surfaces**: Depth is established through **luminance steps** (stepping background fill brightness up or down by 4%–8%) and subtle spacing rather than hard 1px outline boxes.
4. **Deterministic Token Mapping**: All visual parameters are mapped to CSS Custom Properties (`var(--...)`). Hardcoded hex colors or inline styles are strictly prohibited.
5. **4-Mode Responsive Matrix**: Every component is specified across four operational modes:
   - `desktop-dark` (Default baseline context)
   - `desktop-light` (Clean, high-contrast, professional)
   - `mobile-dark` (Thumb-optimized, deep OLED slate)
   - `mobile-light` (iOS/Android native-feel light theme)
6. **Data-Density & Tabular Rigor**: Financial figures utilize `font-variant-numeric: tabular-nums` to ensure strict vertical alignment during live price updates.

---

## 1.2 Adaptive UX Architecture Specification

Roastfolio uses an **Adaptive Hybrid Model**. Rather than building two disconnected apps or blindly squeezing desktop layouts onto mobile screens, components adapt their presentation and interaction pattern based on viewport and input capability.

```
                                [ ONE DESIGN SYSTEM / ROASTFOLIO 2026 ]
                                (Shared Tokens, Colors, Typography, Logic)
                                                     │
                         ┌───────────────────────────┴───────────────────────────┐
                         ▼                                                       ▼
                [ DESKTOP CONTEXT ]                                     [ MOBILE CONTEXT ]
   - Ergonomics: Mouse + Keyboard                         - Ergonomics: One Thumb (Thumb Zone)
   - Layout: Wide 2-3 column grid                         - Layout: VERTICAL (1-column stack)
   - Navigation: Collapsible Sidebar (240px/64px)         - Navigation: Fixed Bottom Tabs + Side Drawer
   - Display: Data tables with filters & sorting          - Display: Cards with touch targets >=44px
   - Interaction: In-Place Card Expansion / Hover         - Interaction: Bottom Sheets / Swipe Gestures + Haptics
```

### Contextual Rules Table:

| UI Dimension | Desktop Context (≥ 768px) | Mobile Context (< 768px) |
| :--- | :--- | :--- |
| **Grid & Layout** | Multi-column grid (2–3 columns side-by-side) | Single column vertical stack (`100%` width) |
| **Primary Navigation** | Collapsible Side Navigation Panel (`240px` expanded / `64px` collapsed icon-rail) + Top Action Bar | Fixed Bottom Tab Bar (`64px` in Thumb Zone) + Slide-Over Side Drawer (`280px` max-width) |
| **Secondary Navigation** | Horizontal Segmented Controls / Top Sub-tabs | Full-width Segmented Controls / Sliding Pill Strips |
| **Data Lists** | High-density data tables (`<thead>`, `<tr>`, `<td>`) with sortable column headers | Card-stack layout (`.holding-card`) with allocation progress bars and large touch targets |
| **Task & Form Entry** | Centered Glassmorphic Modal (`max-width: 540px`) or In-Place Expansion | Bottom Sheet (`max-height: 92dvh`) sliding from screen bottom with drag handle |
| **Click/Touch Target** | Minimum `32px × 32px` | Minimum `44px × 44px` (iOS HIG / Android Accessibility Standard) |
| **Hover & Gestures** | Mouse `:hover` elevation & glow effects enabled (`@media (hover: hover)`) | Touch-safe active states (`:active`), native momentum scrolling, and horizontal snap sliders |

---

## 2. Design Tokens & CSS Variable Registry

```css
:root {
  /* ==========================================================================
     1. DESKTOP & MOBILE DARK MODE (Default System State)
     ========================================================================== */
  --bg-canvas: #090f18;          /* Base app background (Roastfolio Dark Slate) */
  --bg-surface-1: #0e1a2a;       /* Secondary background / cards */
  --bg-surface-2: #132032;       /* Elevated surfaces, hover states, chips */
  --bg-surface-3: #1a2c42;       /* Modals, popups, active states */
  --bg-glass: rgba(14, 26, 42, 0.75); /* Glassmorphism backdrop fill */
  
  /* Text Hierarchy (Dark) */
  --text-primary: #e8f0f8;     /* High-contrast headings & financial figures */
  --text-secondary: #a8c0d8;   /* Field labels, captions, metadata */
  --text-muted: #6a8ba8;       /* Disabled text, inactive placeholders */
  --text-inverse: #090f18;     /* Dark text on bright accent buttons */

  /* Brand Accents (Dark) */
  --accent-primary: #2b88cf;   /* Core brand electric blue */
  --accent-hover: #36a3f0;     /* Hover state for primary actions */
  --accent-glow: rgba(43, 136, 207, 0.25);
  --color-bottle-green: #0d5c3a; /* Deep bottle green for Candlestick Logo Body */

  /* Semantic Financial Colors (Dark - Muzli 2026 Vivid Boost) */
  --color-success: #10b981;    /* Emerald green: Profit / Buy / True */
  --color-success-bg: rgba(16, 185, 129, 0.12);
  --color-danger: #ef4444;     /* Vivid coral/red: Loss / Sell / Anchor */
  --color-danger-bg: rgba(239, 68, 68, 0.12);
  --color-warning: #f59e0b;    /* Amber: Caution / Overdue / #Coping tag */
  --color-warning-bg: rgba(245, 158, 11, 0.12);
  --color-purple: #a855f7;     /* Gamification / Coping Diary / Hypotheses */
  --color-purple-bg: rgba(168, 85, 247, 0.12);

  /* Recap poster (theme-independent, D-047): pastel mood paper with dark ink */
  --recap-up: #d0f5b0;         /* Month up: lime paper */
  --recap-down: #f2c5b0;       /* Month down: peach paper */
  --recap-flat: #d4caf2;       /* Flat or no data: lavender paper */
  --recap-ink: #1c2c22;        /* Poster text and line work */
  --recap-ink-soft: #344634;   /* Poster captions, 6.4:1 or better on every paper */

  /* Borders & Shadows (Dark) */
  --border-subtle: rgba(74, 159, 212, 0.12);
  --border-strong: rgba(74, 159, 212, 0.25);
  --border-glow: rgba(168, 85, 247, 0.3);
  --shadow-sm: 0 1px 4px rgba(0, 0, 0, 0.4);
  --shadow-md: 0 4px 16px rgba(0, 0, 0, 0.5);
  --shadow-lg: 0 8px 32px rgba(0, 0, 0, 0.6);
  --shadow-accent: 0 8px 24px rgba(43, 136, 207, 0.3);

  /* Layout & Glass Filter */
  --blur-glass: blur(12px);
  --radius-sm: 8px;
  --radius-md: 12px;
  --radius-lg: 16px;
  --radius-xl: 24px;

  /* Typography, Spacing, Layout & Motion (theme-independent) */
  --font-sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  --fs-xs: 12px;
  --fs-sm: 13px;
  --fs-md: 15px;
  --fs-lg: 18px;
  --fs-xl: 24px;
  --fs-hero: clamp(2rem, 5vw, 3rem);
  --space-1: 4px;
  --space-2: 8px;
  --space-3: 12px;
  --space-4: 16px;
  --space-5: 24px;
  --space-6: 32px;
  --sidebar-w: 240px;
  --sidebar-w-collapsed: 64px;
  --bottom-tabs-h: 64px;
  --touch-min: 44px;
  --dur-fast: 150ms;
  --dur-base: 200ms;
  --dur-slow: 250ms;
  --ease-enter: cubic-bezier(0.32, 0.72, 0, 1);
  --ease-hover: cubic-bezier(0.2, 0, 0, 1);
  --ease-exit: cubic-bezier(0.4, 0, 1, 1);
  --ease-spring: cubic-bezier(0.34, 1.56, 0.64, 1);
}

/* ==========================================================================
   2. LIGHT MODE OVERRIDES (:root[data-theme="light"], same switch as the app)
   ========================================================================== */
:root[data-theme="light"] {
  --bg-canvas: #f8fafc;          /* Clean light gray canvas */
  --bg-surface-1: #ffffff;       /* Pure white card container */
  --bg-surface-2: #f1f5f9;       /* Elevated light gray fill */
  --bg-surface-3: #e2e8f0;       /* Active / hover surface */
  --bg-glass: rgba(255, 255, 255, 0.85);

  /* Text Hierarchy (Light) */
  --text-primary: #0f172a;     /* Deep slate for WCAG AA readability */
  --text-secondary: #475569;   /* Muted dark slate for captions */
  --text-muted: #5b6b82;       /* Subtle placeholders, 4.95:1 or better on surfaces 0-2 */
  --text-inverse: #ffffff;

  /* Brand Accents (Light) */
  --accent-primary: #1d72b8;   /* Deepened electric blue for 4.5:1 contrast */
  --accent-hover: #155a92;
  --accent-glow: rgba(29, 114, 184, 0.15);
  --color-bottle-green: #064e3b;

  /* Semantic Financial Colors (Light) */
  --color-success: #047857;    /* Deeper emerald green, 5.24:1 on canvas */
  --color-success-bg: rgba(4, 120, 87, 0.1);
  --color-danger: #dc2626;     /* Deep crimson red */
  --color-danger-bg: rgba(220, 38, 38, 0.1);
  --color-warning: #b45309;    /* Darker amber, 4.80:1 on canvas */
  --color-warning-bg: rgba(180, 83, 9, 0.1);
  --color-purple: #9333ea;     /* Vibrant purple */
  --color-purple-bg: rgba(147, 51, 234, 0.1);

  /* Borders & Shadows (Light) */
  --border-subtle: rgba(15, 23, 42, 0.08);
  --border-strong: rgba(15, 23, 42, 0.16);
  --border-glow: rgba(147, 51, 234, 0.25);
  --shadow-sm: 0 1px 3px rgba(0, 0, 0, 0.06);
  --shadow-md: 0 4px 12px rgba(0, 0, 0, 0.08);
  --shadow-lg: 0 12px 32px rgba(0, 0, 0, 0.12);
  --shadow-accent: 0 6px 20px rgba(29, 114, 184, 0.2);
}
```

---

## 3. Navigation Consistency & Rationale Framework

To prevent visual clutter, Roastfolio establishes strict functional rules for every navigation paradigm:

| Navigation Type | UX Purpose & Justification | Desktop Implementation | Mobile Implementation |
| :--- | :--- | :--- | :--- |
| **Primary App Navigation** | Top-level context switching between major screens (Dashboard, Wallets, Transactions, History, Analysis, Coping Diary). | Collapsible Side Navigation Panel (`240px` expanded / `64px` collapsed). Toggleable via `⌘B` or toggle button. Active item gets elevated fill + electric blue left accent bar. | Fixed bottom tab bar (4-5 key icons) in primary Thumb Zone + Slide-Over Side Drawer for secondary modules and settings. |
| **Tabs (Segmented Control)** | Toggling between mutually exclusive sub-views of equal hierarchy within the same screen (e.g., Active Holdings vs The Cemetery). | Full pill strip (`var(--bg-surface-2)`), active tab gets elevated background and accent text. | Full-width segmented pill control, minimum tap height `40px`, sliding pill animation. |
| **Horizontal Touch Sliders / Swiping** | Micro-content discovery without sacrificing vertical scroll real estate (e.g., Streak pills, Daily Mover cards). | Mouse drag / wheel horizontal scroll with subtle right-edge fade mask (`mask-image`). | Native CSS scroll snap (`scroll-snap-type: x mandatory`), touch momentum scrolling enabled. |
| **Carousels** | Sequential story-driven slides where cards must be reviewed step-by-step (e.g., Monthly Recaps / Memory Lane). | Multi-card grid side-by-side or arrow-navigated slide card deck with pagination dots. | 1-card full view with horizontal swipe, page dots at bottom, snap-center alignment. |
| **In-Place Card Expansion (Accordion Grid)** | Secondary detail inspection without leaving dashboard context (e.g., Wallet details, Daily Movers). | Card expands vertically in grid, revealing mini-chart, cash balance, and quick action buttons. | Card expands vertically in stack, pushing lower cards down smoothly. |
| **Bottom Sheets (Slide-up Overlays)** | Temporary task flows originating from touch interactions (e.g., New Transaction form, Holding actions). | Centered glassmorphic modal overlay (`max-width: 540px`) with dim backdrop blur. | Full-width slide-up drawer from bottom (`max-height: 92dvh`), top drag handle, swipe-down dismiss. |
| **Timeline Picker** | Chronological historical navigation for archived reports (e.g. Memory Lane recaps). | Year badge + horizontal month pill strip with active neon outline. | Touch-scrollable horizontal month pill strip with snap to active month. |

---

## 4. Comprehensive Component Catalog across 4 Modes

### 4.1 Headers (Primary & Secondary)
- **UI 20 shell** (D-030): The header is one compact, left-aligned row at
  every width (at most 52px): the current screen title first and the
  live/last-updated status immediately beside it. On mobile the menu button
  comes first. The wordmark and logo live only in the sidebar and the drawer,
  never in the header. The market commentary sits directly under the row with
  the same left padding. Long status messages may wrap rather than overflow.
- **Primary App Header**: Contains App logo (`Roastfolio 📊`), portfolio selector dropdown, global net worth indicator, and settings/theme toggle.
- **Secondary Screen Header**: Displays screen title (e.g., "Asset Analysis"), back button, quick action buttons, and last-updated timestamp.

### 4.2 Data Tables & Grid Systems
- Used in Holdings, Transactions Log, and The Cemetery (AVCO Ledger).
- Supports column sorting (click header to toggle ASC/DESC with chevron), column filtering, search filtering, and inline editing.
- **Mobile Adaptive Switch**: Automatically converts from tabular rows (`<thead>`/`<tbody>`) on desktop to stacked glass cards (`.holding-card`) on mobile screens `< 768px`.

### 4.3 Charts & Interactive Visualizations
- **Performance Line Charts**: Electric blue stroke (`#2b88cf`) with gradient area fill.
- **Scatter Plot & Transaction Markers**: 🟢 BUY (green arrow up), 🔴 SELL (red arrow down), 🟠 SAME-DAY (orange circle).
- **Carry & Drag Bars**: Central split axis showing positive PLN contribution (emerald) vs negative contribution (coral).
- **Topographical Drawdown Lakes**: Gregory Gundersen style descending polygon paths showing peak depth and days underwater.

### 4.4 Calendar & Timeline Pickers
- **Audit Datepicker**: Used for Coping Diary checkpoints with pulsing red overdue indicators.
- **Timeline Picker**: Horizontal month pill strip for archived monthly wraps (`WRAP#MONTH#YYYY-MM`).

### 4.5 Menus, Overlays & Bottom Sheets
- **Contextual Dropdowns**: Translucent glass container (`backdrop-filter: blur(12px)`).
- **"Roastfolio Says" Cards**: Sarcastic commentary cards with left vertical accent bar.
- **Bottom Sheets**: Spring curve animation `cubic-bezier(0.32, 0.72, 0, 1)` with top drag handle pill.

### 4.6 Chips, Badges & Search Inputs
- **Pill Badges**: `TRUE` (emerald green), `FALSE` (amber `#Coping`), `OVERDUE` (pulsing red), `[Nieaktywna hipoteza]` (dark charcoal with `grayscale(0.6)`).
- **Autocomplete Inputs**: Global Ticker Search (Yahoo Finance + Polish TFI) and Coping Diary `@` asset mention autocomplete.

---

## 4.7 Asynchronous States: Loader & Empty State Reuse Policy

To ensure strict visual consistency across the entire application, all asynchronous loading states and empty data views must adhere to the following rules:

### A. Mandatory Reuse of Existing Roastfolio Loader
- **Existing Component**: Roastfolio features a built-in candlestick loader (`.cl-loader`, shown inside a `.card-cl-overlay` on cards and charts, and on the splash screen). See `src/styles/main.css`.
- **Reuse Policy**: Creating new spinners, custom CSS loading wheels, or alternative animated loaders is **strictly prohibited**. Skeleton shapes (`.skeleton-shimmer`, Section 4.15) are allowed only as layout placeholders behind the candle loader (D-011).
- **Execution**: Every async data fetch (API queries, wallet switches, chart re-renders, Analysis lookups) MUST reuse the standard candle loader.

### B. Empty State "Reuse or Create" Protocol
When a component has no data to display (e.g. empty portfolio, no transactions, zero diary entries):
1. **Check Existing Component First**: If an empty state (`.empty-state-card`, mounted as `#dash-empty-state` on the Dashboard) already exists for that component (e.g. Holdings table, Coping Diary empty state), **reuse it immediately**.
2. **Create New Empty State if Absent**: If a newly added component lacks an empty state, create one following the standard 4-part structure:
   - **Muted Icon/Illustration**: Translucent icon with subtle glow.
   - **Sarcastic Heading**: A dry, humorous observation in true Roastfolio tone.
   - **Helpful Context Text**: Explains what data will populate this container.
   - **Primary Action Button (CTA)**: Direct action button to resolve the empty state (e.g., `[ + Create First Portfolio ]`, `[ + New Transaction ]`).

---

## 4.8 Data Table Pagination & Infinite Load Standardization

### A. Desktop Pagination Bar (`.table-pagination-bar`)
- **Location**: Sticky footer bar attached to the bottom edge of data table containers (Holdings, Transactions, The Cemetery).
- **Page Navigation**: `[‹ Previous]` button, interactive page number pills (`1`, `2`, `...`, `12`), and `[Next ›]`. The active page is highlighted with `--accent-primary`.
- **Density Selector**: Glassmorphic dropdown `[ Show: 10 | 25 | 50 | 100 ]` rows per page.
- **Counter**: Precise record indicator: `Showing 1–25 of 184 items` using `tabular-nums`.

### B. Mobile Progressive Load (`.mobile-infinite-trigger`)
- **Card-Stack Footer**: Instead of multi-button pagination, mobile card stacks end with a `44px` touch-optimized action button: `[ Load More (10) ]`.
- **Progress Counter**: Compact text indicator: `Showing 20 of 85 items (23%)`.
- **Intersection Observer**: Optional auto-fetch trigger when scrolling within 100px of the list bottom.

---

## 4.9 Stock Ticker Tape & Market Speedometer Gauge

### A. Ticker Tape (`.ticker-tape-container`)
- **Placement & Motion**: Horizontal bar pinned directly below the primary application header with a smooth, continuous CSS animation (`@keyframes tickerTape`). Pauses automatically on hover (`animation-play-state: paused`).
- **Index Badges**: Real-time ticker cards for the six indices the app tracks (WIG, WIG20, S&P 500, NASDAQ, DAX, MSCI World; see D-017) featuring 24h change pills and, when available, the current price (`WIG20 2,410.50 PLN ▲ +1.2%` in emerald or `S&P 500 5,820.10 USD ▼ -0.4%` in coral red).
- **Interaction**: Clicking any index pill opens a micro-modal with a 5-day mini line chart.

### B. Speedometer Gauge (`.speedometer-gauge-widget`)
- **SVG Arc Surface**: 180° semi-circular gauge with a gradient transitioning from Coral Red (`#EF4444`, Extreme Fear / Deep Drawdown) to Emerald Green (`#10B981`, Peak ATH).
- **Dynamic Needle**: Pulsing purple needle (`#A855F7`) driven by physics-based spring transitions (`cubic-bezier(0.34, 1.56, 0.64, 1)`).
- **Dual Display Modes** (D-006), switched with a segmented control (`role="tablist"`):
  1. *Daily vs Benchmark*: Today's portfolio change against the selected benchmark (current app behaviour).
  2. *Portfolio ATH Distance*: Displays exact portfolio percentage distance from all-time high (e.g. `-5.8% do ATH`).
  A Fear & Greed mode is parked (OQ-5).
- **Viewport Adaptation**: Full `180px` diameter widget on desktop; compact `120px` arc widget on mobile screens.

---

## 4.10 Contextual Help, Tooltips & Rich Hover Cards

### A. Elevation & Anti-Glare Visual Tokens
- **Background Fill**: Elevated surface token `--bg-surface-3` (`#1A2C42` / `rgba(26, 44, 66, 0.85)` with `backdrop-filter: blur(12px)`).
- **Border & Glow**: `1px solid var(--border-strong)` (`rgba(74, 159, 212, 0.25)`) with subtle glow shadow `var(--shadow-md)`.
- **Typography**: `13px` Semi-Bold heading (`--text-primary: #e8f0f8`) with `tabular-nums` for numeric figures; `12px` Regular body text (`--text-secondary: #a8c0d8`) with `1.4` line height. Pure white (`#FFFFFF`) is strictly avoided to eliminate glare on dark OLED screens.
- **Pointer Arrow**: `6px` SVG arrow matching the card background.

### B. Functional Variants
1. **Micro Tooltip**: Compact label (`padding: 6px 10px`, `border-radius: 6px`) for icon-only buttons or acronyms (e.g. `TWR: Time-Weighted Return`).
2. **Rich Hover Card**: Detailed diagnostic card (`max-width: 280px`, `padding: 12px 16px`) showing metric definitions, trend indicators (`🟢 +2.4%`), and an optional sarcastic *"Roastfolio Says"* tip in purple (`var(--color-purple)`).
3. **Interactive Hotspot (`(?)` Iskra)**: Educational onboarding trigger featuring a pulsing purple dot (`var(--color-purple)`) or `(?)` badge.

### C. Interaction Dynamics & Mobile Protocol
- **Intent Delay**: `200ms` hover delay before popping up to avoid accidental flickering when moving the cursor across dense data tables.
- **Animation**: `150ms` spring enter transition (`scale(0.96) → scale(1.0)` with `cubic-bezier(0.2, 0, 0, 1)`), `100ms` exit.
- **Mobile No-Hover Protocol**: On touch devices (`@media (hover: none)`), tooltips are triggered via a `300ms` press-and-hold gesture with haptic feedback (`UIImpactFeedbackGenerator`), or tapping a dedicated `(?)` icon, displaying as a Bottom Sheet.

---

## 4.11 Progressive User Guide & On-Demand Help Center Architecture

To eliminate monolithic, scrolling "walls of text" in traditional documentation, Roastfolio replaces static user guides with a **3-Tier Interactive Progressive Disclosure Help System**:

```
                                [ ROASTFOLIO USER GUIDE ARCHITECTURE ]
                                                   │
      ┌────────────────────────────────────────────┼────────────────────────────────────────────┐
      ▼                                            ▼                                            ▼
[ TIER 1: IN-CONTEXT HOTSPOTS ]           [ TIER 2: SEARCH-FIRST HELPBAR ]           [ TIER 3: ACCORDION KNOWLEDGE HUB ]
• Pulsing (?) icons next to complex terms  • Instant ⌘K / Top Search Command Bar     • Categorized expandable cards
• Short 1-2 sentence micro-tooltips        • Instant answer pills with deep-links    • Filterable by feature / wallet type
• Triggered on hover (desktop) / tap (mob) • Zero scrolling needed                   • Searchable FAQ & step-by-step guides
```

### A. Tier 1: In-Context Hotspots & Micro-Tooltips (Proactive Assistance)
- **Inline Placement**: Dotted underlines or pulsing `(?)` hotspots directly adjacent to UI metrics (e.g. *TWR Return*, *AVCO Ledger*, *ATH Drawdown*, *Coping Checkpoints*).
- **Zero Scroll Context**: Hovering or tapping reveals instant contextual guidance right where the user is working.

### B. Tier 2: Search-First Command Palette / HelpBar (`⌘K` / Global Search)
- **On-Demand Search**: Triggered by pressing `⌘K` (Desktop) or tapping the Search icon in the header (Mobile).
- **Live Answer Cards**: As the user types (e.g. *"How do I edit ATH?"* or *"What is AVCO?"*), matching answer pills display key steps instantly with direct CTA action buttons (e.g., `[ Take me to ATH Editor → ]`).

### C. Tier 3: Adaptive Accordion Knowledge Hub (Categorized Reference)
- **Categorized Sections**: Content is broken into 5 collapsible glassmorphic accordion cards:
  1. 🚀 **Getting Started & CSV Imports** *(Holdings, Brokerage Files)*
  2. 📊 **Understanding Metrics** *(TWR, Benchmarks, Carry & Drag)*
  3. 💼 **Wallet Management & AVCO** *(Active Holdings vs The Cemetery)*
  4. 🧠 **Coping Diary & Hypotheses** *(Tags, Checkpoints, Overdue Audits)*
  5. 🛡️ **Security & Privacy** *(AWS Cognito, JWT, Data Isolation)*
- **Viewport Behavior**:
  - *Desktop*: 2-column layout with left sticky category navigation and right expandable accordion cards.
  - *Mobile*: Single-column vertical stack where tapping a category smoothly expands its sub-items without horizontal overflow or infinite scrolling.

---

## 4.12 Dropdown Overflow & Picker Specification

Section 8.3 rejects full-screen mega-menus for long option lists. This section is the replacement and applies to every picker (wallet filter, benchmark selector, global ticker search).

### A. Desktop: Max-Height Sticky Search Dropdown
- **Container**: Anchored to its trigger, `--bg-surface-3` fill with `--shadow-md`, `max-height: min(360px, 60dvh)`, internal vertical scroll.
- **Sticky Search**: A search input stays pinned at the top of the list so the user can filter without scrolling back.
- **Dismissal**: `Esc`, outside click, or selecting an option. The page behind stays fully visible.

### B. Mobile: Slide-Up Bottom Sheet
- **Container**: Bottom sheet (`max-height: 92dvh`) with a drag handle, entering with `--ease-enter` and leaving with `--ease-exit`.
- **Targets**: Every option row is at least `--touch-min` (44px) tall.

The wording of this section is reconstructed from the reference in Section 8.3 and is awaiting confirmation (OQ-2).

---


## 4.13 Collapsible Side Navigation Panel & Mobile Drawer Specification

To maximize screen real estate and maintain clean spatial hierarchy across desktop, tablet, and mobile views, Roastfolio utilizes a **Collapsible Side Navigation Panel (Sidebar)**.

### A. Desktop Sidebar Architecture (`.sidebar-nav`)
- **Dual Operational Modes**:
  - **Expanded State (`width: 240px`)**: Displays the full `roastfolio` wordmark, Candlestick "R" logo, quick Portfolio Selector dropdown pill, primary module links with icons + text, and a bottom utility section.
  - **Collapsed Icon Rail (`width: 64px`)**: Reduces the sidebar to a sleek icon-only column. Ideal for high-density analysis and multi-column grid views.
- **Keyboard Shortcut & Collapse Toggle**:
  - Global hotkey `⌘B` (or `Ctrl+B`) instantly toggles between Expanded and Collapsed states.
  - A subtle `[ ◄ / ► ]` collapse button is anchored at the bottom of the sidebar.
- **Visual Elevation & Tokens**:
  - **Background Fill**: `--bg-glass` (`rgba(14, 26, 42, 0.75)`) with `backdrop-filter: blur(16px)`.
  - **Border**: `1px solid var(--border-subtle)` on the right edge.
  - **Active State Indicator**: Active nav link features an elevated fill (`var(--bg-surface-2)`), electric blue text (`var(--accent-primary)` / `#2B88CF`), and a `3px` vertical left accent bar (`var(--accent-primary)`).
  - **Collapsed Hover Tooltips**: In icon-rail mode, hovering over an icon displays a Rich Micro-Tooltip (`.sidebar-tooltip`) after a `150ms` delay specifying the screen name.

```
┌─────────────────────────────────────────┐  ┌──────────────────────┐
│  roastfolio 📊              [ ◄ Collapse ]│  │  📊    [ ► Expand ]  │
├─────────────────────────────────────────┤  ├──────────────────────┤
│  ▼ Portfolio: Main Wealth (PLN)         │  │  ▼ (Main)            │
├─────────────────────────────────────────┤  ├──────────────────────┤
│  ▌ 🏠 Control Room                      │  │  ▌ 🏠  (Dashboard)   │
│    💼 Wallets & AVCO Hub                │  │    💼  (Wallets)      │
│    📑 Transactions Log                  │  │    📑  (Transactions) │
│    📈 Asset Analysis                    │  │    📈  (Analysis)     │
│    🧠 Coping Diary (#Hypotheses)        │  │    🧠  (Coping)       │
│    📜 Memory Lane Recaps                │  │    📜  (Recaps)       │
├─────────────────────────────────────────┤  ├──────────────────────┤
│  ❓ Help & Guide (⌘K)                   │  │  ❓  (Help)          │
│  ⚙️ Settings                            │  │  ⚙️  (Settings)      │
└─────────────────────────────────────────┘  └──────────────────────┘
            EXPANDED (240px)                       COLLAPSED (64px)
```

### B. Tablet & iPadOS Adaptability
- **Auto-Collapse Heuristic**: On tablet viewports (768px – 1023px in portrait or Stage Manager split view), the sidebar automatically defaults to the `64px` Collapsed Icon Rail to preserve canvas width.
- **Slide-Over Overlay Mode**: Tapping the top hamburger icon (`☰`) smoothly expands the `240px` sidebar as a floating overlay drawer with an ambient backdrop dim (`rgba(9, 15, 24, 0.6)`), closing automatically upon route selection.

### C. Mobile Slide-Over Drawer (`.mobile-side-drawer`)
- **Thumb-Zone Integration**: The mobile primary workflow relies on the **Fixed Bottom Tab Bar (`64px`)** for the 4 primary destinations (Dashboard, Wallets, Coping Diary, Analysis).
- **Secondary Drawer Trigger**: Tapping the `☰` icon in the top header or performing a right-swipe edge gesture opens the **Slide-Over Side Drawer** (`width: 280px`, `max-width: 85vw`).
- **Drawer Contents**: Houses secondary features (*The Cemetery, Memory Lane Recaps, CSV Data Importer, Account Settings, Theme Toggle, and User Guide*).
- **Dismissal Physics**: Smooth spring physics (`cubic-bezier(0.32, 0.72, 0, 1)`), dismissible via backdrop tap, left-swipe gesture, or `[ ✕ ]` close button.

---


## 4.14 Motion Architecture & Animation System ("Vibe Design" Physics)

To achieve a modern, expensive, and high-performance aesthetic (benchmarked against 2026 Muzli trends and products like Linear, Arc, and Raycast), Roastfolio treats motion not as decoration, but as a functional interaction layer.

```
                              [ ROASTFOLIO MOTION ARCHITECTURE ]
                                              │
       ┌──────────────────────────────────────┼──────────────────────────────────────┐
       ▼                                      ▼                                      ▼
[ TIMING & SPRINGS ]                   [ COMPOSITED GPU TRANSFORMS ]          [ HAPTIC & MICRO-JOBS ]
• 150ms – 300ms duration rule          • animate ONLY transform & opacity     • 4 Jobs: Feedback, Status,
• cubic-bezier(0.32, 0.72, 0, 1) enter • zero layout thrashing (60 FPS)       Error-reduction, Humanizing
• cubic-bezier(0.2, 0, 0, 1) hover     • transform: translate3d / scale       • UIImpactFeedbackGenerator
```

### A. Timing Windows & Spring Physics Rules
1. **The 150ms–300ms Golden Window**:
   - All transition durations MUST fall within **150ms to 300ms** (Material Design 3 / Userpilot 2026 benchmark).
   - Transitions faster than `150ms` appear jarring or invisible; transitions slower than `300ms` feel laggy and introduce perceived latency.
   - **One-shot data entrances** (D-034) are the only exception: when data first arrives, a graphic may settle into place for up to `1.2s` (the ATH lake filling, the ATH breakout line drawing, the gauge needle sweep). They run once, never block input, use only `transform` and `opacity` (or SVG stroke offsets) and are removed by `prefers-reduced-motion`. Later updates of the same graphic use the 150ms–300ms window.
2. **Bezier Curve Registry**:
   - **Enter / Expand Curve**: `cubic-bezier(0.32, 0.72, 0, 1)` — Physics-based spring enter that decelerates smoothly into place.
   - **Micro-Hover Curve**: `cubic-bezier(0.2, 0, 0, 1)` — Rapid, tight response for cursor hover cards and button micro-scales (`scale(1.02)`).
   - **Exit / Dismiss Curve**: `cubic-bezier(0.4, 0, 1, 1)` — Accelerating exit curve (`150ms` duration).

### B. GPU-Accelerated Compositing & 60 FPS Rule
- **Composited Properties ONLY**: Animations MUST alter only GPU-composited CSS properties: `transform` (`translate3d`, `scale3d`, `rotate3d`), `opacity`, and `backdrop-filter`.
- **Forbidden Animated Properties**: Never animate `width`, `height`, `margin`, `padding`, or `top/left/right/bottom` directly. Animating box-model layout properties triggers expensive CPU reflows and drops frame rates below 60 FPS on mobile OLED devices.
- **Hardware Acceleration**: Use `will-change: transform, opacity` or `transform: translateZ(0)` on complex cards (Hero Card, Glassmorphic Islands, Ticker Tape).

### C. Haptic Feedback & Gesture Discovery
- **Touch Haptics**: Pair all mobile touch interactions (swiping bottom sheets, pill switching, Coping Diary tag selection, FAB taps) with system-level haptics (`UIImpactFeedbackGenerator` light/medium/heavy).
- **Contextual Gesture Discovery**: Provide a subtle pulse animation (`.gesture-hint`) the first time a user encounters a swipeable card or bottom sheet handle.

---

## 4.15 Shared Element Transitions, Morphs & FLIP Execution

When expanding cards into detail views (e.g. expanding a Wallet Tile into full sub-account analytics, or clicking a Coping Diary hypothesis card), Roastfolio utilizes the **FLIP Technique** (First, Last, Invert, Play) to morph elements seamlessly without context loss.

### A. Card-to-Modal Morphing Specs
```
┌──────────────────┐                                                     ┌──────────────────────────┐
│  Wallet: IKE     │  ──( Tap / Click )──► [ FLIP Invert Matrix ] ──►     │  Full Sub-Account Hub    │
│  42,850 PLN      │                       Animate Bounds & Blur          │  Chart, Holdings, Actions│
└──────────────────┘                                                     └──────────────────────────┘
   FIRST STATE                             INVERT TRANSFORMATION                     LAST STATE
```

1. **First State**: Card sits in its grid/stack bounds (`getBoundingClientRect()`).
2. **Last State**: Detail view opens as a centered modal or slide-up bottom sheet.
3. **Invert**: The browser calculates scale and translate offsets between First and Last bounds.
4. **Play**: The element animates smoothly over `250ms` using `cubic-bezier(0.32, 0.72, 0, 1)` while morphing `border-radius` (from `16px` to `24px`) and backdrop blur (`backdrop-filter: blur(16px)`).

### B. Production CSS & React Specification for LLMs (Claude 3.5 / 3.7 Sonnet)

```css
/* ==========================================================================
   ROASTFOLIO UTILITY ANIMATIONS (Muzli 2026 Standard)
   ========================================================================== */

/* 1. Glassmorphic Island Hover Micro-Elevation */
.glass-island {
  background: var(--bg-glass);
  backdrop-filter: var(--blur-glass);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-lg);
  transition: transform 200ms cubic-bezier(0.2, 0, 0, 1),
              border-color 200ms ease,
              box-shadow 200ms ease;
  will-change: transform, box-shadow;
}

.glass-island:hover {
  transform: translateY(-2px) scale(1.01);
  border-color: var(--border-strong);
  box-shadow: var(--shadow-md), 0 0 20px var(--accent-glow);
}

/* 2. Pulsing Educational Hotspot (?) */
@keyframes hotspotPulse {
  0% { transform: scale(1); box-shadow: 0 0 0 0 var(--color-purple-bg); }
  70% { transform: scale(1.15); box-shadow: 0 0 0 8px rgba(168, 85, 247, 0); }
  100% { transform: scale(1); box-shadow: 0 0 0 0 rgba(168, 85, 247, 0); }
}

.hotspot-pulse {
  animation: hotspotPulse 2s infinite cubic-bezier(0.4, 0, 0.6, 1);
  color: var(--color-purple);
  cursor: pointer;
}

/* 3. Skeleton shape placeholder (sits behind the candle loader, never replaces it) */
@keyframes shimmerWave {
  0% { background-position: -200% 0; }
  100% { background-position: 200% 0; }
}

.skeleton-shimmer {
  background: linear-gradient(
    90deg,
    var(--bg-surface-1) 25%,
    var(--bg-surface-2) 37%,
    var(--bg-surface-1) 63%
  );
  background-size: 200% 100%;
  animation: shimmerWave 1.8s infinite ease-in-out;
  border-radius: var(--radius-sm);
}
```

---

## 4.16 Modern "Expensive" Aesthetic & Dark-First Hierarchy (Muzli 2026 Benchmark)

To ensure Roastfolio feels like a $100M luxury financial tool (inspired by Linear, Arc Browser, and Raycast), the visual architecture strictly enforces **Muzli 2026 Dark-First Design System Standards**:

```
┌─────────────────────────────────────────────────────────────────────────────────────────────────┐
│ BASE APP CANVAS (--bg-canvas: #090f18 - Dark Obsidian Slate with ambient radial glow gradients) │
│                                                                                                 │
│   ┌─────────────────────────────────────────────────────────────────────────────────────────┐   │
│   │ ELEVATED SURFACE 1 (--bg-surface-1: #0e1a2a - 5% Luminance Step, Card Container)        │   │
│   │                                                                                         │   │
│   │   ┌─────────────────────────────────────────────────────────────────────────────────┐   │   │
│   │   │ GLASSmorphic ISLAND 2.0 (--bg-glass: rgba(14,26,42,0.75) + blur(16px))          │   │   │
│   │   │ 1px solid var(--border-subtle: rgba(74,159,212,0.12)) + Subtle Ambient Glow      │   │   │
│   │   │ Text: #E8F0F8 (Off-White Glare-Free) | Figures: tabular-nums                       │   │   │
│   │   └─────────────────────────────────────────────────────────────────────────────────┘   │   │
│   └─────────────────────────────────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────────────────────────────────┘
```

### A. The 4-Tier Luminance Elevation Architecture
- **Pure Black (#000000) Prohibition**: Pure pitch-black backgrounds cause severe eye strain and text halation effects.
- **Dark Obsidian Canvas (`--bg-canvas: #090f18`)**: Base background uses a rich, dark slate blue tone that feels organic and high-end on OLED hardware.
- **Luminance Elevation Steps**: Depth is established by stepping surface fills up by **5% to 8% luminance**:
  1. `--bg-canvas` (`#090f18`): Deep app canvas.
  2. `--bg-surface-1` (`#0e1a2a`): Primary cards, sidebars, data table containers.
  3. `--bg-surface-2` (`#132032`): Elevated chips, hover states, active tab pills.
  4. `--bg-surface-3` (`#1a2c42`): Command Palette (`⌘K`), dropdowns, modals, floating tooltips.

### B. Glassmorphism 2.0 (Surgical Backdrop Blur)
- **Surgical Restraint**: Glassmorphism is used exclusively for floating, temporary, or elevated containers (Hero Net Worth Card, Hover Cards, Command Palette, Bottom Sheets).
- **Data Table Isolation**: Dense data tables and financial ledgers use solid opaque surfaces (`--bg-surface-1`) to guarantee 100% legibility and prevent background noise from bleeding through numbers.
- **Hardware Fallback**: On budget mobile devices, `backdrop-filter: blur(...)` gracefully falls back to solid `--bg-surface-1` (`#0e1a2a`).

### C. Anti-Glare Micro-Typography & Precision Borders
- **Glare-Free Off-White Text (`#E8F0F8`)**: Primary text uses an off-white tint (`#E8F0F8` to `#A8C0D8`) rather than pure `#FFFFFF` to reduce eye fatigue while maintaining WCAG AA **4.5:1 contrast**.
- **Micro-Borders**: Separators use ultra-subtle `1px` translucent borders (`rgba(74, 159, 212, 0.12)` for subtle, `rgba(74, 159, 212, 0.25)` for strong) to create crisp outline precision without heavy black shadows.
- **Tabular Figures**: All financial metrics, returns, and ticker prices enforce `font-variant-numeric: tabular-nums` for rock-solid vertical alignment.
- **Brand Identity Anchor**: Integrates the official **Candlestick "R" Monogram Logo** (Bottle Green `#0D5C3A` body, Neon Purple `#A855F7` wicks) alongside the lowercase **`roastfolio`** brand wordmark.

---

## 5. Screen Layout Architecture & Model Delegation

Screen-level layouts and specific view compositions are delegated to the core product domain model. The Design System provides the foundational token layer, layout grids, responsive breakpoints, and component library (Sections 1 to 4, 7 and 8) that any screen specification model can compose dynamically.

Each screen that has been through the mockup workflow (D-008) is registered in its own screen registry (Appendix A for the Dashboard, Appendix B for Wallets) with its data inventory, so the redesign can never silently drop information that the current app shows.

---
## 6. Implementation Checklist for LLM AI Generators (Claude 3.5 / 3.7 Sonnet)

When generating HTML, CSS, React, or JS code from this design system:
- [ ] **Dark-First Tokens**: Use `var(--bg-canvas: #090f18)` as base and enforce 4-tier tonal elevation (`var(--bg-surface-1)` to `3`). Never hardcode hex values.
- [ ] **Glassmorphic Islands**: Apply `.glass-island` (`backdrop-filter: blur(16px)` + `1px solid var(--border-subtle)`) to elevated Hero cards, modals, and hover cards.
- [ ] **Animation Constraints**: Animate ONLY `transform`, `opacity`, and `backdrop-filter`. Keep duration within `150ms – 300ms` using `cubic-bezier(0.32, 0.72, 0, 1)`.
- [ ] **Tabular Numerics**: Apply `font-variant-numeric: tabular-nums` to all prices, percentages, balances, and dates.
- [ ] **Thumb Target Ergonomics**: Enforce minimum `44px × 44px` touch targets on mobile with `touch-action: manipulation`.
- [ ] **Async & Empty States**: Reuse the candle loader (`.cl-loader` inside `.card-cl-overlay`) for loading states and build empty states using the 4-part `.empty-state-card` structure.
- [ ] **Wordmark & Logo**: Render brand title as lowercase **`roastfolio`** and use the Candlestick "R" logo token palette (`#0D5C3A` + `#A855F7`).

---

## 7. Official Brand Logo Specification

### A. Logo Geometry & Concept (Candlestick Monogram "R")
- **Visual Fusion**: Combines the iconic candlestick chart (*candlestick body*) with the monogram letter **R** into a single, clean monoline symbol.
- **Hollow Candlestick Body**: The vertical stem of the letter R forms a hollow, contoured candlestick body with top and bottom wicks.
- **Letter Loop & Leg**: The top loop and right leg of the letter R smoothly close the monogram geometry.

### B. Color Tokens & Brand Palette
- **Candlestick Body**: Deep Bottle Green (`#0D5C3A` / `--color-bottle-green`) contour fill, symbolizing mature financial growth, portfolio stability, and positive TWR.
- **Monogram "R" & Wicks**: Electric Neon Purple (`#A855F7` / `--color-purple`), ensuring 100% contrast against dark OLED slate backgrounds and aligning with the Coping Diary reflection theme.
- **PWA Tile Canvas**: Dark Obsidian Slate (`#090F18` / `--bg-canvas`) tile with `24px` border radius and subtle ambient glow shadow.

### C. Brand Wordmark & Case Rule
Aligning with 2026 dark-first fintech design trends (Muzli, Linear, Arc):
- **App Header & Navigation Wordmark**: Rendered strictly in all-lowercase `roastfolio` (never uppercased by CSS `text-transform`).
- **PWA App Icon Title**: `roastfolio` (matches `name` and `short_name` in `src/manifest.json`).
- **Wrapped & Shareable Cards**: Wordmark variants for chat-native social sharing are not decided yet (OQ-1). The current monthly recap cover uses plain `roastfolio`.
- **Formal Documentation & Legal**: Standard sentence case `Roastfolio` is reserved exclusively for investor briefs, legal terms, and press releases.


---

## 8. Comprehensive Architecture & UI/UX Design Alternatives Analysis

This section serves as a permanent reference library documenting the alternative layout paradigms, interaction models, and architectural patterns evaluated during the design of Roastfolio 2026. Each entry provides a thorough technical analysis of how the pattern operates, its visual mechanics, pros and cons, and the engineering rationale for Roastfolio's selected approach.

---

### 8.1 Layout & Spatial Structural Alternatives

#### Alternative 1: Morphing Card Pattern (Shared Element Transitions / In-Place Card Expansion)



* **Detailed Mechanics & Technical Operation**:
  - Upon user interaction (click/tap), the card element computes its initial bounding client rect (`getBoundingClientRect()`).
  - The DOM node modifies its layout properties to target expanded dimensions (`width`, `height`).
  - An invert transform matrix calculates scale and translate offsets (`translate3d`, `scale3d`).
  - A 60 FPS GPU-accelerated spring animation (`cubic-bezier(0.32, 0.72, 0, 1)`, 250ms) plays, morphing border-radius, background translucency, and internal element visibility (`opacity`). The FLIP diagram is in Section 4.15.
* **Pros & User Experience Strengths**:
  - Provides a seamless spatial mental model where data never leaves its visual origin point.
  - Eliminates jarring full-page context switches, preserving cognitive flow when inspecting individual wallet balances or daily movers.
  - Delivers a premium, native iOS App Store / Linear-style micro-interaction that boosts perceived performance.
* **Cons & Engineering Trade-offs**:
  - High GPU re-paint and compositor overhead when multiple morphing cards trigger simultaneously on low-end mobile hardware or battery-saver modes.
  - Complex CSS grid reflow: Expanding a card inline within a multi-column CSS grid requires surrounding sibling cards to smoothly shift positions, often causing layout jitter.
  - Difficult edge-case handling on iPad Split View and Stage Manager where dynamic viewport resizing interrupts active transition keyframes.
* **Roastfolio Architectural Verdict**:
  - **Adopted as Tier 2 In-Place Expansion (Constrained Vertical Accordion)**: Selected for Dashboard Wallet Tiles and Daily Mover cards, but strictly constrained to vertical accordion expansion within the container grid rather than unconstrained 3D viewport morphing. This preserves spatial continuity while maintaining 60 FPS performance across all devices.

---

#### Alternative 2: Master-Detail Split Pattern (Two-Column Columnar Flow / Split-Pane View)



* **Detailed Mechanics & Technical Operation**:
  - The viewport is permanently split into a primary Master List Pane (30%–40% width) and a secondary Detail Content Pane (60%–70% width).
  - Selecting an entity in the Master List updates the application state (`selectedEntityId`) without triggering page navigation.
  - The Detail Pane listens to state changes and re-renders its view in-place, maintaining scroll position in the Master List.
* **Pros & User Experience Strengths**:
  - Exceptional operational density for desktop power users and landscape iPad workflows (e.g. reviewing dozens of Coping Diary hypotheses or AVCO trades sequentially).
  - Reduces click depth to zero: switching between items requires a single click with zero loading lag.
  - Maximizes wide-screen desktop real estate without leaving empty horizontal whitespace.
* **Cons & Engineering Trade-offs**:
  - Fails on mobile viewports (< 768px): Dual panes cannot coexist in narrow portrait screens without reducing font sizes below WCAG readability limits or forcing horizontal scrollbars.
  - Demands strict state isolation to prevent memory leaks when rapidly clicking through complex chart-rendering detail views.
* **Roastfolio Architectural Verdict**:
  - **Adopted for Desktop & iPad Landscape (Coping Diary & Asset Analysis)**: Implemented as the primary layout for wide screens, paired with an **Adaptive Mobile Switch** that automatically collapses the Master-Detail split into a single-column drill-down stack with native back-button navigation on mobile screens (< 768px).

---

#### Alternative 3: Floating Glassmorphic Islands (Decoupled Canvas Layout)

* **Detailed Mechanics & Technical Operation**:
  - UI containers are completely detached from traditional full-width structural blocks and rendered as self-contained "islands" floating over a deep ambient background canvas (`--bg-canvas`).
  - Depth is established using heavy backdrop filters (`backdrop-filter: blur(16px)`), translucent fill layers (`--bg-glass`), and multi-layered ambient drop shadows (`--shadow-lg`).
* **Pros & User Experience Strengths**:
  - High aesthetic polish aligning with 2026 cutting-edge SaaS design trends (Arc Browser, Linear, macOS Sonoma).
  - Creates clear visual separation between distinct functional domains (e.g. Hero Net Worth vs Benchmark Matrix) without requiring heavy 1px border dividers.
  - Allows subtle background lighting gradients (e.g. emerald glow for profit, purple glow for Coping Diary) to bleed through containers softly.
* **Cons & Engineering Trade-offs**:
  - Heavy GPU rendering burden: Overlapping multiple `.glass-island` containers triggers expensive compositor passes, dropping scroll frame rates on mid-range smartphones.
  - Contrast degradation: Translucent glass floating over variable background glows can violate WCAG AA text contrast thresholds (4.5:1) if background color bleeding is unconstrained.
* **Roastfolio Architectural Verdict**:
  - **Adopted with Containerless Luminance Guidance**: Selected for elevated Hero cards, Command Palettes, and Modals, but constrained to solid luminance-step surface fills (`--bg-surface-1`, `--bg-surface-2`) on mobile to ensure 60 FPS scrolling and rock-solid WCAG AA text readability.

---

### 8.2 User Guide & Onboarding Architecture Alternatives

#### Alternative 1: Monolithic Single-Page User Manual (Wall of Text)
* **Detailed Mechanics**: A long, continuous documentation web page containing all user guides, feature explanations, and FAQ lists in a single scrollable container.
* **Pros**: Simple to generate and publish statically; easy for search engines to index.
* **Cons**: Severe scroll fatigue; user research demonstrates >82% mobile drop-off rate when users are forced to leave their active task context to read a documentation wall.
* **Roastfolio Architectural Verdict**: **Rejected for In-App Use (Retained only as printable PDF export)**. Replaced by Section 4.11's 3-Tier Progressive User Guide (In-Context Hotspots, Search-First HelpBar (`⌘K`), and Accordion Knowledge Hub).

#### Alternative 2: Modal Overlay Product Tour (Multi-Step Wizard)
* **Detailed Mechanics**: A sequential series of modal dialogs or dimmed backdrop spotlights forcing the user to click "Next" through 5–10 steps upon first launch.
* **Pros**: Guarantees that every new user is exposed to key feature locations.
* **Cons**: High user annoyance; over 88% of users instinctively click "Skip Tour" or "Close" within 2 seconds without absorbing information, creating friction before time-to-first-value.
* **Roastfolio Architectural Verdict**: **Rejected**. Replaced by non-intrusive, on-demand contextual hotspots (`(?)` icons) and interactive empty states that guide users as they interact naturally with data.

---

### 8.3 Navigation & Dropdown Overflow Alternatives

#### Alternative 1: Full-Screen Overlay Mega-Menu
* **Detailed Mechanics**: Opening a dropdown (such as the Portfolio Picker) covers the entire screen with a semi-opaque modal overlay displaying all accounts and options.
* **Pros**: Provides unlimited space for listing dozens of options without internal scrolling.
* **Cons**: Completely obscures the user's active financial context (e.g. Net Worth figures or trade charts); feels jarring and disruptive, especially on iPad Stage Manager and desktop windows.
* **Roastfolio Architectural Verdict**: **Rejected**. Replaced by Section 4.12's Max-Height Sticky Search Dropdowns on Desktop and Slide-Up Bottom Sheets on Mobile.

---

### 8.4 Dashboard Market Visualization Alternatives

#### Alternative 1: Embedded Heavy Canvas Candlestick Chart (TradingView Widget)
* **Detailed Mechanics**: Embedding a full interactive HTML5 Canvas candlestick charting engine directly inside the main Dashboard hero card.
* **Pros**: Gives immediate access to technical analysis drawing tools, volume indicators, and minute-by-minute price candles on the home screen.
* **Cons**: Violates the Tier 1 Hero State principle ("At-a-glance status answering 'How am I doing today?' in < 2 seconds"); introduces 2MB+ JavaScript bundle overhead, slowing cold app boot times significantly.
* **Roastfolio Architectural Verdict**: **Rejected for Dashboard Home**. Replaced on the Dashboard by the lightweight Performance Line Chart and Multi-Region Benchmark Matrix. The heavy candlestick charting engine is housed exclusively on the dedicated Asset Analysis screen.

---

## 9. Decision Log

Every design decision taken while reviewing mockups is recorded here. The `Check` column is executable: `./test.sh design` evaluates it against the current mockups, so a later change that contradicts an earlier decision fails the test.

Status values: `active` (approved by the owner), `provisional` (proposed by the assistant, awaiting owner confirmation), `superseded` (replaced, kept for history; no check).

Check syntax: `dom: <css selector>` (at least one match in the mockup), `count: <css selector> = <n>` (exactly n matches), `no-dom: <css selector>` (no match), `css: <regex>` (matches the mockup or token CSS), `none`. A check applies to the dashboard mockup unless it starts with a scope prefix such as `@wallets dom: ...`.

| ID | Status | Decision | Check |
| :--- | :--- | :--- | :--- |
| D-001 | active | The app adopts v9 tokens through a mapping layer: v9 `--bg-*` and `--text-*` tokens coexist with legacy `--brand-*` and `--fintech-*` until every screen is migrated. The accent is `#2b88cf`. | `css: --accent-primary:\s*#2b88cf` |
| D-002 | active | Desktop primary navigation is the collapsible sidebar (240px expanded, 64px icon rail). It ships together with the Dashboard redesign. | `dom: nav.sidebar-nav[data-state]` |
| D-003 | active | Mobile primary navigation is a fixed bottom tab bar with 4 destinations plus a slide-over drawer for the rest. | `dom: nav.bottom-tabs a` |
| D-004 | active | Monthly and Yearly Summary share one card with a segmented control. | `dom: .period-card [role="tablist"] [role="tab"]` |
| D-005 | active | The engagement strip becomes compact chips inside the hero card. | `dom: .hero-card .eng-chips .eng-chip` |
| D-006 | superseded | The gauge had two modes: daily vs benchmark, and distance to ATH. Replaced by D-022 (gauge shows only today vs benchmark) and D-027 (ATH distance is the lake). | none |
| D-007 | active | Roast reaction buttons stay hidden until the roast card is tapped. | `dom: .roast-card .roast-reactions[hidden]` |
| D-008 | active | Mockup first: every screen gets an HTML mockup in `design/mockups/` that the owner approves before anything is implemented in `src/`. | `dom: html[data-mockup="dashboard"]` |
| D-009 | provisional | The light theme switches with `:root[data-theme="light"]` (as the app does) instead of `body.light-theme`. | `css: :root\[data-theme="light"\]` |
| D-010 | provisional | Light-mode `--text-muted`, `--color-success` and `--color-warning` are darkened so they meet the 4.5:1 rule of Section 4.16.C (see Section 10). | `css: --color-success:\s*#047857` |
| D-011 | provisional | The existing candle loader (`.cl-loader` in `.card-cl-overlay`) is the only loader. Skeleton shapes may sit behind it as placeholders. | `dom: .card-cl-overlay .cl-loader` |
| D-012 | provisional | Collapsing the sidebar swaps its width instantly and fades labels with `opacity`, because animating `width` is forbidden by Section 4.14.B. | `dom: .sidebar-nav .nav-label` |
| D-013 | provisional | All motion honours `prefers-reduced-motion`. | `css: prefers-reduced-motion` |
| D-014 | provisional | The ticker tape is mounted once. The current app mounts it twice (top on mobile, inside the gauge card on desktop). | `count: .ticker-tape-container = 1` |
| D-015 | provisional | The mobile gauge-per-wallet carousel is removed. Wallet gauges live only in the Control Room cards. | `no-dom: .gauge-carousel-track` |
| D-016 | provisional | Drawdown from ATH is shown with a "lake" graphic whose water level reflects the depth, tying to the Drawdown Lakes in Statistics. | `dom: .hero-card .ath-lake` |
| D-017 | provisional | The ticker tape lists the six indices the app tracks: WIG, WIG20, S&P 500, NASDAQ, DAX and MSCI World. | `dom: .ticker-tape-container [data-index-id="MSCI_WORLD"]` |
| D-018 | provisional | Section 2 gains typography, spacing, layout and motion tokens (`--fs-*`, `--space-*`, `--dur-*`, `--ease-*`) so mockups never hardcode them. | `css: --dur-base:\s*200ms` |
| D-019 | provisional | The active navigation item keeps `--text-primary` text and shows the accent only on its icon and left bar, because `--accent-primary` text on `--bg-surface-2` is 4.32:1 in dark mode (Section 10). | `css: \.nav-item\[aria-current="page"\] \.ico` |
| D-020 | provisional | Accordion content (Control Room wallets, benchmark lists) appears with a short fade-and-rise and never animates `height`. | `dom: .wallet-card .wallet-more[hidden]` |
| D-021 | active | The Dashboard hero follows direction C: the roast is the headline, with total value and today's change under it. | `@dashboard-d-player-v2 dom: .hero .hero-roast [data-field="roast-message"]` |
| D-022 | superseded | The hero used a gauge for today's portfolio and benchmark returns. Replaced by the approved Shared axis in D-055. | none |
| D-023 | active | Main column order: hero, benchmark chart, ATH with the last 6 months, and the Summary (month and year against benchmarks) at the very bottom. | `@dashboard-d-player-v2 dom: .col-main > .hero + .bench + .ath-six + .summary` |
| D-024 | active | The right column holds Today's Movers, then Accounts. | `@dashboard-d-player-v2 dom: .col-rail > .movers + .accounts` |
| D-025 | superseded | The benchmark chart showed only the benchmark with a "coming soon" slot for the portfolio line. Replaced by D-029. | none |
| D-026 | active | Frameless layout (Section 1.1, principle 3): no cards, borders or shadows around areas. Space and hairlines separate sections. Rounded shapes remain only for chips, pills, buttons, avatars and floating islands (sidebar, drawer, bottom tabs, player). The browser test scans every screen that carries `data-frameless`. | `@dashboard-d-player-v2 dom: html[data-frameless]` |
| D-027 | provisional | ATH distance is shown by the lake graphic with its numbers, not by a second gauge mode. | `@dashboard-d-player-v2 dom: .ath-six .ath-lake[data-field="gauge-ath"]` |
| D-028 | provisional | On mobile the order is hero, benchmark chart, Today's Movers, Accounts, ATH, last 6 months, Summary. Daily information comes first, analysis last. | `@dashboard-d-player-v2 css: \[data-o="6"\]` |
| D-029 | active | Updated with owner approval 2026-11-05: "Portfolio vs benchmark · Since previous close" plots returns at 1-minute resolution using each instrument's previous close, preserving opening gaps instead of zeroing them. The curve is synthesised in the browser from minute bars, cash and previous-close metadata (no new backend storage). The time window still starts at the benchmark open and both lines are delayed 15 minutes. The benchmark line ends at session close; "Portfolio window" can extend the portfolio to 24 hours. The info button explains constant FX, separately fetched daily quotes and missing-data behavior. | `@dashboard-d-player-v2 dom: .bench .intraday-comparison [data-field="intraday-window"]` |
| D-030 | active | The header is one compact left-aligned row at every width: title and live status, with the menu button first on mobile. The wordmark appears only in the sidebar and drawer (Section 4.1). | `@dashboard-d-player-v2 no-dom: .top-bar .brand` |
| D-031 | superseded | The phone hero kept roast and gauge side by side. D-055 replaces this with a full-width vertical hierarchy. | none |
| D-032 | active | The ATH lake uses a logarithmic distance scale so a 0.3% dip on a large portfolio is visible and a 50% drawdown still fits. The scuba diver releases rising tank bubbles only while diving. The Danger zone begins below −5%; below −12%, the danger marker and label pulse neon red. All lake motion respects reduced-motion preferences. | `@dashboard-d-player-v2 dom: .ath-lake[data-state]` |
| D-033 | active | A new all-time high shows a one-shot breakout banner: a sparkline draws through the dashed ATH ceiling, then the badge shimmers. It replays only when the recorded ATH changes. | `@dashboard-d-player-v2 dom: .ath-celebration .ath-ceiling` |
| D-034 | provisional | One-shot data entrance animations may last up to 1.2s; interactive transitions stay within 150ms to 300ms (Section 4.14). | `@dashboard-d-player-v2 css: @keyframes ath-draw` |
| D-035 | provisional | Wallets uses the dashboard's frameless language (D-026): one `h1` in the top bar, a glowing hero with the selected wallet's total, then hairline-separated sections in a main column and a 340px rail. Below 1100px the rail drops under the main column. | `@wallets count: h1 = 1` |
| D-036 | provisional | Wallets are switched with a row of pill chips (name and total) acting as one tablist. "All wallets" is first; "New wallet" opens an inline form next to it instead of a separate panel. | `@wallets dom: .w-switcher [role="tab"][aria-selected="true"]` |
| D-037 | provisional | Wallet allocation is a single stacked bar with a legend, and each holding row repeats its share as a thin bar. It replaces the donut, which was hard to read with more than five holdings. | `@wallets dom: .w-alloc .alloc-bar` |
| D-038 | provisional | "All wallets" is read-only. One note above the holdings explains it, and trade buttons, Quick entry, rename and delete are hidden, instead of a "Read only" badge on every row. | `@wallets dom: .w-readonly-note` |
| D-039 | provisional | Transactions are entered in a glass sheet (right side on desktop, bottom sheet on phones) with the type as a segmented tablist and a live review before saving. Wallet settings (benchmark, ATH, rename, delete) are inline in the rail, not in a modal. | `@wallets dom: .tx-sheet[role="dialog"][aria-modal="true"] [data-field="tx-type"]` |
| D-040 | provisional | On phones "New transaction" is a glass pill above the bottom tabs, and the page reserves bottom padding so it never covers the last row. | `@wallets css: \.w-fab` |
| D-041 | provisional | History splits into Overview (performance charts) and Summaries (monthly recap) with one page-level segmented tablist under the commentary. Both panels are frameless, like the dashboard (D-026). | `@history dom: .hx-sections[role="tablist"] [aria-selected="true"]` |
| D-042 | provisional | One sticky filter bar (wallet chips and a single ALL/5Y/3Y/1Y/YTD/1M/1W range, default 1Y) drives every Overview chart. It replaces the separate range pickers of the value, return and benchmark charts. | `@history dom: .hx-filters [data-field="history-range"]` |
| D-043 | provisional | The Overview opens with a value hero: total, gain in the range, invested capital, deposits and market gain, next to a value area chart with a dashed invested-capital line, deposit markers and a scrub readout. | `@history dom: .hx-hero [data-field="history-value-chart"]` |
| D-044 | provisional | Cumulative return and Return vs Benchmark merge into one Return chart with a %/PLN toggle. Benchmark series chips appear only in % mode; PLN mode shows a note that benchmarks have no PLN value. | `@history dom: .hx-return [data-field="history-benchmark-series"]` |
| D-045 | provisional | Monthly and Daily change sit side by side as a compact pair (one column on phones). Monthly is a bar chart. Daily is a scatter of one dot per session, with halos on the best and worst day and a dashed average line. Daily % and Daily PLN merge behind one toggle and show at most 90 sessions. | `@history dom: .hx-pair .hx-monthly + .hx-daily .hx-scatter-svg` |
| D-046 | provisional | Summaries is an editorial recap: a poster cover (D-047), a strip of three big numbers, then numbered chapters 01–07 separated by hairlines in a two-column grid, with no cards. The journey chart fills the gap between the portfolio and the benchmark as "Your lead". | `@history dom: .rc-story .rc-numbers + .rc-grid` |
| D-047 | provisional | The recap poster is the one printed object allowed on a frameless screen, together with its mini preview in the share invite. Its pastel paper follows the period mood (`--recap-up`, `--recap-down`, `--recap-flat`) in both themes, all text uses `--recap-ink` or `--recap-ink-soft`, and the Spotify-style type runs the TWR up to 7rem. A "Beat the WIG" sticker shows only when the benchmark was beaten. | `@history dom: .rc-poster[data-mood] [data-field="recap-twr"]` |
| D-048 | provisional | Recap periods use a navigator, not a select: a Monthly / Yearly segmented control, a timeline strip that shows each period's return with year marks and a dot on the live period, and previous / next buttons. A share invite ends the recap with a poster preview and a switch for PLN amounts, which stay hidden by default. The headline is built from data, in priority order: (1) beat or trailed the benchmark, plus the carry holding's share of the gain or the anchor's cost; (2) a new all-time high; (3) the sign-based fallback. Stories that need new backend logic, such as positions sold just before a rally, are future work. | `@history dom: .rc-nav [data-field="recap-period-type"]` |

| D-049 | superseded | Analysis initially used a persistent company list beside details. Replaced by D-050 after review identified lost table width and missing contextual help. | none |
| D-050 | active | Approved 2026-11-02: Analysis gives the chart and financial statements the full content width. Company search and favorites open in an on-demand dialog, a bottom sheet on mobile. Help popovers explain price returns, indicators, fundamentals and statement units. The metric column stays pinned during horizontal table scrolling. | `@analysis dom: dialog.a-company-picker + .a-detail [data-help="statements"]` |
| D-051 | active | Approved 2026-11-02: Deep Ocean replaces the ATH lake. The component study is retained in `design/mockups/components/ath-ocean-options.html`, outside the full-screen registry. Beach at ATH, snorkeling through -2%, scuba below; Relax/Explore/Danger accents are separate, with Danger below -5%. Default linear ticks are 0/-5/-10/-15%, expanding for larger drawdowns. The 30-day low uses historical running peaks; missing data is not zero. Illustrative colors stay local to the SVG; surrounding UI uses tokens. Production behavior is covered by the ocean cases in `tests/test_ui20_dashboard_browser.py`. | `@ath-ocean-options count: #abyss-sharks .shark-patrol = 3` |

| D-052 | active | Approved 2026-11-03 under D-008: Statistics uses five frameless analytical sections with independent wallet controls, accessible disclosures and responsive benchmark rows. The valuation-path and lake-drawdown charts keep their original UI titles and independent X ranges, side by side on desktop and stacked below 900px. Production retains the existing API, calculations and Chart.js engine; the mockup remains deterministic. | `@statistics dom: main[data-field="statistics-screen"] details[data-field="statistics-snapshots"]` |
| D-053 | active | Approved 2026-11-03 under D-008: Transactions uses frameless turnover KPIs, an activity calendar and monthly turnover above a ledger with a separate filter toolbar and 12-row pagination. Combined filters retain independent KPI, calendar and chart totals. Mobile keeps operation, asset and signed value; date and wallet stay in asset metadata, while existing edit actions expose all fields. Automatic cash rows remain read-only. Production reuses the ledger API and mutation validation; no sample data is used. | `@transactions dom: main[data-field="transactions-screen"] table[data-field="transactions-ledger"]` |
| D-054 | active | Owner approved 2026-11-03 under D-008. Coping Diary keeps the desktop master-detail workflow: conviction ledger and selected Focus Sheet remain visible together. Search and tag filters, open-checklist filtering, concise state/asset/date summaries, and distinct sections for field note, investment thesis, dated checkpoints and running comments are implemented in the production renderer. Phones use a one-column list/detail drill-down with an explicit back action; the composer is a bottom sheet. Inactive hypotheses, linked assets, existing API/local fallback semantics and the shared app shell are preserved. Production browser regressions use deterministic mocked API responses. | `@diary dom: main[data-field="diary-screen"] [data-field="diary-composer"]` |
| D-055 | active | Owner approved Shared axis and contextual effects on 2026-11-05 under D-008. Daily Verdict occupies the main column beside Today's Movers from the first dashboard row, with the same width as the visible portfolio-versus-benchmark return chart. Accounts begin beside that chart in the row below. The separate benchmark price chart is collapsed by default and renders on demand. The hero orders daily percentage return, PLN return, a shared benchmark axis, spread, full roast and total value. Both-negative outperformance uses amber, both-positive underperformance stays neutral, and opposite-sign results get the strongest accents. A 0.05% neutral zone suppresses effects. Effects last 1.8 seconds and replay every 30 seconds only while visible; they respect reduced motion and never move data markers. Production preserves API calculations and roast reactions. | `@daily-verdict-shared-axis dom: .hero #dash-daily-return` |

| D-056 | active | Owner approved the daily-return share poster on 2026-11-17 under D-008. The Daily Verdict share action opens an accessible preview with post 4:5 and story 9:16 formats, optional PLN amount, large daily return, and the actual delayed intraday portfolio-versus-benchmark curves. PNG creation stays local; native file sharing supports installed social apps and WhatsApp where available, with download fallback. Preserve opening gaps, missing chart segments, quote timestamps, constant-FX disclosure and previous-close baseline. Freeze the data at preview open, identify older sessions, and never invent chart data. | `@daily-return-share dom: #poster` |
| D-057 | active | Owner approved the Retirement redesign on 2026-12-04 under D-008. Implement the responsive presentation in `src/index.html` and `src/styles/retirement.css`, preserving the existing simulation, saved plans, validations, API behavior and financial calculations. Keep portfolio return, benchmark spread, baselines and units explicit. | `@retirement dom: [data-field="retirement-screen-heading"]` |
| D-058 | active | Owner approved the Achievements redesign on 2026-12-04 under D-008. Implement the responsive shared shell in `src/achievements.html` and `src/styles/achievements.css`; preserve the existing XP engine, streaks, milestones, filters, monthly recap and badge detail behavior. | `@achievements dom: [data-field="achievements-heading"]` |
| D-059 | active | Owner approved the Sign In redesign on 2026-12-14 under D-008. The public auth screen uses Roastfolio's original logo, a centered espresso illustration whose candles draw sequentially before analysis lines, responsive layout and both themes. Preserve Cognito sign-in, signup, verification and reset flows; the illustration must not block or replace auth actions. | `@sign-in dom: [data-field="signin-candlestick-canvas"]` |
| D-060 | active | Owner approved the Yearly Audit concept under D-008. History / Summaries offers monthly and annual stories from dated portfolio history. Annual return uses unit-price TWR; monthly gaps remain unavailable, benchmark spread is in percentage points, turnover is trading volume, and external flows are not return. Curated commentary is deterministic and cannot invent market causes. The private poster is generated locally and excludes identity, holdings and PLN amounts. | `@yearly dom: [data-field="yearly-return"]` |
| D-061 | active | Owner approved the Yearly Audit revision: dated daily portfolio and benchmark points, an entire-month selection with monthly TWR, interactive observed drawdown lakes with peak, recovery, duration and depth, monthly BUY/SELL activity, and market comparisons explaining 0%, portfolio and benchmark markers. Missing portfolio observations split chart segments; the benchmark joins quotes up to four calendar days apart without inventing point values. Open and incomplete lakes remain labelled. The recap poster follows the monthly share dialog, defaults to hiding PLN amounts and permits explicit opt-in; identity and holdings remain excluded. Annual email was later approved as a letter in the monthly recap email style, with the same recipients, notification switch and amount-hiding setting. | `@yearly dom: [data-field="yearly-drawdown"]` |
| D-062 | active | The annual email's Then and Now table shows individual holdings above 10% at the start or at least 5% at year end. Smaller year-end holdings are grouped only in the allocation bar. A position fully sold during the year shows the latest SELL date in the closing column. The trading summary reports total turnover and omits a BUY/SELL nominal split. | `@yearly dom: [data-field="yearly-trading-activity"]` |

## 10. Consistency Contract

The tests in `tests/test_design_system_doc.py`, `tests/test_design_mockups_contract.py` and `tests/test_design_mockups_browser.py` enforce this document. Run them with `./test.sh design`, after every mockup change and periodically.

What is enforced:
- **Document health**: section numbers are unique, every `Section N.M` reference resolves, no inline code was lost, Decision Log syntax is valid, and class names the document calls "existing" exist in `src/styles/main.css`.
- **Token parity**: the CSS blocks in Section 2 are identical to `design/tokens-v9.css`. Regenerate the file with `.venv/bin/python design/design_system.py --write-tokens`.
- **Mockup rules**: no hardcoded colours, only defined tokens, no forbidden animated properties, `transition` durations of 150ms to 300ms, hover effects only inside `@media (hover: hover)`, tabular numerals on financial figures, lowercase wordmark, no new spinners, `touch-action: manipulation` on controls.
- **Decisions and data**: every `active` or `provisional` decision check in Section 9 passes, and every field in the screen's registry exists in its mockup. Every screen mockup also carries the Shell and Market ticker fields of Appendix A.
- **Browser checks**: no horizontal overflow at 1440px, 1024px, 768px and 390px, text contrast of at least 4.5:1 (3:1 for large text) in both themes, measured on the rendered pixels behind each text box (so gradients and glass count), touch targets of at least 44px on mobile, and working segmented controls and theme switch.
- **Explorations**: files in `design/explorations/` are unapproved design directions. They must obey every rule above and keep every field of their screen's registry, but they are exempt from the Decision Log checks until one direction is chosen. Decisions about an exploration use the scope prefix, for example `@dashboard-d-player-v2 dom: ...`.
- **Frameless**: on a screen marked `data-frameless` the browser test fails on any element of at least 160x72px with a corner radius of 12px or more that also has a background, border or shadow, unless it is a glass island, the empty state card or the loading overlay.

Process: the owner comments on a mockup, the assistant changes the mockup and, when a decision changes, updates Section 9 and the screen's registry in the same change. The test run proves the three still agree.

### Contrast Contract

Foreground tokens must reach the ratio on every listed background token, in that theme.

| Theme | Foreground | Backgrounds | Ratio |
| :--- | :--- | :--- | :--- |
| dark | --text-primary, --text-secondary, --text-muted | --bg-canvas, --bg-surface-1, --bg-surface-2 | 4.5 |
| dark | --accent-primary, --color-success, --color-danger, --color-warning | --bg-canvas, --bg-surface-1 | 4.5 |
| dark | --color-purple | --bg-canvas | 4.5 |
| dark | --text-inverse | --accent-primary | 4.5 |
| light | --text-primary, --text-secondary, --text-muted | --bg-canvas, --bg-surface-1, --bg-surface-2 | 4.5 |
| light | --accent-primary, --color-success, --color-danger, --color-warning, --color-purple | --bg-canvas, --bg-surface-1 | 4.5 |
| light | --text-inverse | --accent-primary | 4.5 |

### Known Contrast Limits

These pairs are below 4.5:1. They may carry text only when it is at least 24px, or at least 18.66px and bold (3:1 large-text rule), or purely decorative. The measured ratio is verified by the test, so this table cannot drift.

| Theme | Foreground | Background | Ratio |
| :--- | :--- | :--- | :--- |
| dark | --color-purple | --bg-surface-1 | 4.42 |
| dark | --accent-primary | --bg-surface-2 | 4.32 |
| dark | --color-danger | --bg-surface-2 | 4.36 |
| light | --color-danger | --bg-surface-2 | 4.41 |

## 11. Open Questions

| ID | Question |
| :--- | :--- |
| OQ-1 | Which wordmark variants should Wrapped and shareable cards use? The values were lost from the source file. |
| OQ-2 | Please confirm the reconstructed wording of Section 4.12 and of the repaired inline code in Section 8. |
| OQ-3 | v9 Section 4.13 shows a portfolio selector pill at the top of the sidebar. The app has wallets, not portfolios. Keep a wallet filter there or drop it? |
| OQ-5 | Should the Fear and Greed gauge mode from v9.0 return later? It is parked for now. |

## Appendix A. Screen Registry: Dashboard

Every row is a piece of information that the current Dashboard shows (source: `src/index.html` and `src/scripts/dashboard.js`). The mockup must expose each one as `data-field="<field>"`. Removing a row requires an explicit decision in Section 9.

### Shell
| Field | Shows |
| :--- | :--- |
| `brand-wordmark` | Lowercase `roastfolio` wordmark and logo |
| `live-data-status` | Live price refresh status |
| `market-commentary` | Market commentary line |
| `nav-dashboard` | Navigation: Dashboard |
| `nav-wallets` | Navigation: Wallets |
| `nav-portfolio` | Navigation: Portfolio |
| `nav-history` | Navigation: History |
| `nav-statistics` | Navigation: Statistics |
| `nav-retirement` | Navigation: Retirement |
| `nav-transactions` | Navigation: Transactions |
| `nav-analysis` | Navigation: Analysis |
| `nav-diary` | Navigation: Coping Diary |
| `nav-guide` | Navigation: User Guide |
| `theme-switch` | Dark and Light switch |
| `user-card` | User name and role |
| `brand-footer` | Powered by TOMINEX and the version tag |

### Market ticker
| Field | Shows |
| :--- | :--- |
| `index-WIG` | WIG change |
| `index-WIG20` | WIG20 change |
| `index-SP500` | S&P 500 change |
| `index-NASDAQ` | NASDAQ change |
| `index-DAX` | DAX change |
| `index-MSCI_WORLD` | MSCI World change |

### Engagement
| Field | Shows |
| :--- | :--- |
| `eng-level` | Level name, XP and progress to the next level |
| `eng-streak-contribution` | Deposit streak |
| `eng-streak-checkin` | Active days streak |
| `eng-streak-withdrawal` | Withdrawal-free streak |
| `eng-streak-goal` | Goal streak |
| `eng-streak-green` | Green months streak |
| `eng-badge` | Most recent badge and tier |
| `eng-all` | Link to all achievements |

### Hero
| Field | Shows |
| :--- | :--- |
| `total-value` | Portfolio total value |
| `daily-pln` | Daily change in PLN |
| `daily-pct` | Daily change in percent |
| `ath-drawdown-pct` | Drawdown from ATH in percent |
| `ath-drawdown-pln` | Drawdown from ATH in PLN |
| `ath-value` | Last recorded ATH value |
| `ath-date` | Last recorded ATH date |
| `ath-celebration` | New all-time-high banner |
| `sparkline-6m` | Six-month returns sparkline |

### Gauge and roast
| Field | Shows |
| :--- | :--- |
| `gauge-daily` | Daily change gauge |
| `gauge-benchmark-name` | Selected benchmark name |
| `gauge-benchmark-pct` | Selected benchmark daily change |
| `gauge-ath` | ATH distance lake (D-032) |
| `roast-message` | Roast comment |
| `roast-reactions` | Good, Repetitive, Wrong and Boring feedback buttons |

### Portfolios Control Room
| Field | Shows |
| :--- | :--- |
| `wallet-name` | Wallet name |
| `wallet-dial` | Daily change dial |
| `wallet-total` | Wallet total value |
| `wallet-daily-pct` | Wallet daily change in percent |
| `wallet-daily-pln` | Wallet daily change in PLN |
| `wallet-ath-status` | Wallet ATH status or drawdown |

### Monthly and Yearly summary
| Field | Shows |
| :--- | :--- |
| `monthly-return-pln` | Monthly return in PLN |
| `monthly-return-pct` | Monthly return in percent |
| `monthly-benchmark-score` | Benchmarks overtaken versus lost |
| `monthly-benchmark-list` | Per-benchmark list |
| `monthly-goal-deposit` | Monthly deposit goal progress |
| `monthly-goal-return` | Monthly return goal progress |
| `yearly-return-pln` | Yearly return in PLN |
| `yearly-return-pct` | Yearly return in percent |
| `yearly-benchmark-score` | Benchmarks overtaken versus lost |
| `yearly-benchmark-list` | Per-benchmark list |
| `yearly-goal-deposit` | Yearly deposit goal progress |
| `yearly-goal-return` | Yearly return goal progress |

### Today's Movers
| Field | Shows |
| :--- | :--- |
| `mover-logo` | Company logo |
| `mover-name` | Company name |
| `mover-spark` | Price sparkline |
| `mover-range-toggle` | 1D and 1Y toggle |
| `mover-price-pln` | Price in PLN |
| `mover-price-orig` | Price in original currency |
| `mover-pct` | Daily change in percent |
| `mover-volume` | Volume pace badge |
| `mover-daily-pln` | Daily change in PLN |

### Benchmark chart
| Field | Shows |
| :--- | :--- |
| `bench-title` | Benchmark title |
| `bench-change` | Change badge |
| `bench-ohlc` | OHLC legend |
| `bench-range` | 1D, YTD and 1Y range buttons |
| `bench-type` | Line and Candle switch |
| `intraday-comparison` | Portfolio vs benchmark since the open, minute by minute (D-029) |
| `intraday-window` | Portfolio window: benchmark session or 24 hours |
| `intraday-status` | Latest values of both lines and the 15-minute delay note |

### States
| Field | Shows |
| :--- | :--- |
| `state-loading` | Candle loader state |
| `state-empty` | Empty portfolio state |

## Appendix B. Screen Registry: Wallets

Every row is a piece of information or a control that the current Wallets screen offers (source: `src/index.html` and `src/scripts/manage.js`). The mockup `design/mockups/wallets.html` must expose each one as `data-field="<field>"`, together with the Shell and Market ticker fields of Appendix A. Removing a row requires an explicit decision in Section 9.

### Wallet switcher and hero
| Field | Shows |
| :--- | :--- |
| `wallet-switcher` | All wallets first, then each wallet with its total |
| `wallet-create` | New wallet name, create button and validation message |
| `wallet-name` | Selected wallet name |
| `wallet-total` | Selected wallet total value |
| `wallet-daily` | Today's change in PLN and % |
| `wallet-annual-return` | Annualised return |
| `wallet-ath` | Distance from the all-time high, ATH value and date |
| `wallet-counts` | Number of holdings, cash positions and transactions |
| `wallet-value-history` | Value history chart with deposit markers |
| `wallet-allocation` | Allocation by holding, cash included |
| `wallet-history-link` | Link to the wallet's transaction history |
| `tx-open` | Opens the transaction form |

### Holdings
| Field | Shows |
| :--- | :--- |
| `holdings-view` | Active holdings or The Cemetery |
| `holding-company` | Logo, company name and ticker |
| `holding-realized` | Past realized profit or loss (AVCO) on a position still held |
| `holding-units` | Shares held |
| `holding-value` | Current value |
| `holding-today` | Today's change in PLN and % |
| `holding-alloc` | Share of the wallet |
| `holding-actions` | Buy more and Sell, or the Cash tag |

### The Cemetery
| Field | Shows |
| :--- | :--- |
| `cemetery-count` | Number of closed positions and net realized result |
| `cemetery-filter` | Show all, still held or closed |
| `cemetery-asset` | Asset name, ticker and status |
| `cemetery-lifespan` | Opened and closed dates and duration (sortable) |
| `cemetery-return` | Total realized return in PLN and % (sortable) |

### Quick entry
| Field | Shows |
| :--- | :--- |
| `quick-entry-input` | Plain-language transaction input |
| `quick-entry-examples` | Example phrases that fill the input |
| `quick-entry-actions` | Full form and Save entry |
| `quick-entry-status` | Parse result or error |

### Wallet settings
| Field | Shows |
| :--- | :--- |
| `wallet-settings` | Settings for the selected wallet |
| `wallet-benchmark` | Benchmark used for comparisons |
| `wallet-ath-setting` | Automatic ATH or a manual ATH date and value |
| `wallet-rename` | Rename the wallet |
| `wallet-delete` | Delete the wallet |

### Transaction form
| Field | Shows |
| :--- | :--- |
| `tx-type` | Buy, Sell, Deposit, Withdrawal or Dividend |
| `tx-date` | Transaction date |
| `tx-asset-search` | Source (Yahoo Finance or Polish TFI) and asset search results |
| `tx-quantity` | Quantity with Max for sells |
| `tx-price` | Price per share and currency |
| `tx-total` | Trade value |
| `tx-advanced` | Commission and comment |
| `tx-auto-cash` | Add missing cash automatically before a buy |
| `tx-review` | Review of type, asset, quantity, value and cash effect |
| `tx-submit` | Cancel and Save |

### States
| Field | Shows |
| :--- | :--- |
| `wallets-loading` | Candle loader state |
| `wallets-empty` | No wallets yet |

## Appendix C. Screen Registry: History

Every row is a piece of information or a control that the current History screen offers (source: `src/index.html`, `src/scripts/chart.js` and `src/scripts/monthly-audit.js`). The mockup `design/mockups/history.html` must expose each one as `data-field="<field>"`, together with the Shell and Market ticker fields of Appendix A. Removing a row requires an explicit decision in Section 9.

### Overview
| Field | Shows |
| :--- | :--- |
| `history-sections` | Overview and Summaries tabs |
| `history-wallet-filter` | All wallets or a single wallet |
| `history-range` | Shared time range for every chart |
| `history-value` | Total value, gain in the range, invested capital, deposits and market gain |
| `history-value-chart` | Value over time with invested capital and deposit markers |
| `history-return-mode` | Return in % or PLN |
| `history-benchmark-series` | Benchmarks drawn next to the portfolio |
| `history-return-chart` | Cumulative return of the portfolio and benchmarks |
| `history-monthly-metric` | Monthly gain or deposits |
| `history-monthly-chart` | Monthly bars with best, worst and positive months |
| `history-daily-mode` | Daily change in % or PLN |
| `history-daily-chart` | Daily dots with best, worst, up days and the average |

### Summaries
| Field | Shows |
| :--- | :--- |
| `recap-period-type` | Monthly or yearly recaps |
| `recap-month-picker` | Month timeline with each month's return, previous and next |
| `recap-year-picker` | Year timeline with each year's return |
| `recap-share` | Share the recap |
| `recap-title` | Month and year |
| `recap-headline` | One-line verdict on the month |
| `recap-twr` | Time-weighted return for the month |
| `recap-nominal` | Nominal change, net of deposits |
| `recap-benchmarks` | Benchmark returns and the gap to each |
| `recap-commentary` | Roast commentary |
| `recap-numbers` | Three headline numbers: green sessions, carry share, best day |
| `recap-journey` | Day-by-day portfolio vs benchmark with a day slider |
| `recap-ath-status` | All-time high status in the month |
| `recap-best-worst` | Best and worst day |
| `recap-calendar` | Daily heatmap calendar |
| `recap-movers` | Holdings that moved the month most |
| `recap-goal` | Retirement goal progress |
| `recap-avco` | Realized and unrealized gains, dividends, Belka tax estimate |
| `recap-markets` | Major markets in the month |
| `recap-seasonality` | How the same month did in previous years |
| `recap-flows` | Deposits and withdrawals |
| `recap-efficiency` | Efficiency leader and profit engine |
| `recap-wallets` | Per-wallet return, deposits and change |
| `recap-trading` | Turnover, buys and sells, largest transactions |
| `recap-share-invite` | Poster preview, amounts switch, share and download |

### States
| Field | Shows |
| :--- | :--- |
| `history-loading` | Candle loader state |
| `history-empty` | No history yet |

## Appendix D. Screen Registry: Portfolio

Proposed mockup: `design/mockups/portfolio.html`, pending owner approval before implementation in `src/` (D-008). Uses sample data only. Retains the current Portfolio screen's total and per-wallet composition, wallet filter and holdings information. The shared Shell and Market ticker fields from Appendix A also apply.

Desktop shows a dense holdings table; mobile shows compact rows with a bottom-sheet detail view. Purchase value, price, daily return, YTD, total return, profit/loss and portfolio weight remain available in position details. Summary returns describe open-position valuation, not historical TWR or XIRR. Wallet management remains on the Wallets screen.

| Field | Shows |
| :--- | :--- |
| `portfolio-scope` | Total portfolio or selected wallet |
| `portfolio-value` | Current value in PLN |
| `portfolio-today` | Daily change since previous close, in PLN and percent |
| `portfolio-return` | Unrealized gain and return versus purchase value |
| `portfolio-cost` | Purchase value of open positions |
| `portfolio-wallet-filter` | Total and per-wallet values, returns and selection |
| `portfolio-allocation-group` | Asset-class or quote-currency grouping |
| `portfolio-composition` | Allocation of the selected portfolio or wallet |
| `portfolio-search` | Search by asset name, ticker or wallet |
| `portfolio-sort` | Sort by value, return, daily return or name |
| `portfolio-holdings` | Asset, wallet, PLN price, today, YTD, value, gain, return and weight |
| `portfolio-details` | All position metrics including purchase value and quantity |
| `portfolio-loading` | Shared candle loader |
| `portfolio-empty` | Search empty state with recovery action |

## Appendix E. Screen Registry: Analysis

Approved mockup: `design/mockups/analysis.html` (2026-11-02, D-008, D-050). Implemented in the Analysis section of `src/index.html`, `src/styles/analysis.css` and `src/scripts/analysis.js`. The mockup retains deterministic samples; the application uses its existing API, favorites and Lightweight Charts engine. Quote and reporting currencies are returned separately by `/asset-analysis`. The shared Shell and Market ticker fields from Appendix A also apply. Portfolio remains a non-linked label in the mockup; its existing mockup is retained.

The data inventory follows `src/index.html` and `src/scripts/analysis.js`. Company selection and favorites open on demand, leaving the full width for charts and statements. On mobile the picker is a bottom sheet; the table scrolls within its own region with metric names pinned. Help buttons open dismissible context popovers accessible by pointer or keyboard. Favorites persist only in mockup-local storage. Weekly averages use 50/100/250 trading-day samples and are unavailable in the intraday view. The chart is a price line for this first design proposal; it is not a replacement for the production chart engine.

Production retains the existing MA10/20/50 calculations over bars (not fixed weeks), all dynamic statement metrics and the Trend column. Help labels document these semantics. The quote header shows the last available bar close with its date, not a separately fetched live quote. Changing indicators or theme redraws cached history; changing ticker, period or wallet fetches data. Out-of-order responses are ignored, and failures show an inline retry action. Offline regressions live in `tests/test_analysis_browser.py`.

| Field | Shows |
| :--- | :--- |
| `analysis-search` | Company name or ticker search |
| `analysis-favorites` | Favorite companies, quotes, daily returns and selection |
| `analysis-empty` | Empty company list with recovery action |
| `analysis-quote` | Selected company, ticker, exchange, currency, price and daily change |
| `analysis-favorite-toggle` | Add or remove selected company from favorites |
| `analysis-chart` | Price history with wallet-scoped buy and sell markers |
| `analysis-range` | 1D, 1W, 1M, YTD, 1Y, 5Y and ALL ranges |
| `analysis-range-return` | Price return for the selected range, not portfolio return |
| `analysis-scope` | All wallets, one wallet or hidden transaction markers |
| `analysis-indicators` | Volume, 10/20/50-week moving averages and MACD |
| `analysis-transactions` | Buy/sell date, quantity and wallet for the visible range |
| `analysis-loading` | Shared candle loader and chart failure recovery |
| `analysis-fundamentals` | Sector, industry, market cap, trailing/forward P/E, dividend yield and 52-week high/low |
| `analysis-financials` | Financial statement values and currency |
| `analysis-statement-type` | Income statement or cash flow statement |
| `analysis-statement-period` | Annual or quarterly reporting periods |
| `analysis-context-help` | Definitions for price returns, transaction markers, indicators, fundamental metrics and financial statement units |

## Appendix F. Screen Registry: Statistics

Approved mockup: `design/mockups/statistics.html` (2026-11-03, D-008, active D-052). Implemented in `src/index.html`, `src/styles/statistics.css` and the existing `src/scripts/statistics.js`. Production uses the real portfolio, snapshot, benchmark and underwater APIs; no mockup data or local sample charts are copied into the application. Shared shell and market ticker fields are inherited from Appendix A through `screen_fields("statistics")`; Statistics alone is the current navigation destination, never Portfolio. The retained mockup labels samples as illustrative, non-live data.

The approved chart titles remain **Valuation Path vs High-Water Mark** and **The Lakes (Underwater Drawdown %)**. They are side by side from 900px and stacked below it. Each retains its own data dates and X axis; no shared scrubber or synchronized date assumption is introduced. Production adds keyboard-accessible lake selection, tokenized chart colors, contextual help, independent wallet selectors and 12-row pagination for benchmark and snapshot tables.

All values are derived from a fixed daily sample history ending 30 October 2026 and its transaction ledger. Monthly gain and return use the existing Modified Dietz midpoint-flow convention. Daily records divide net gain by the previous snapshot value; daily snapshot table returns use Modified Dietz, preserving the current distinction. Unit-price returns and HWM exclude deposits. XIRR uses dated investor cash flows and terminal value, not a proxy for period return. Records use snapshot value ATH, while underwater charts use unit-price HWM. Records and benchmarks use only the deterministic all-wallet summary dataset, without a wallet selector. Underwater lakes, heatmap and snapshots retain independent wallet selections; date controls clip only underwater charts, not all-time lake records. Missing benchmark observations remain unavailable, never zero; win denominators count only comparable months. Sample filters recalculate outputs and do not claim to refresh live data. Local Lucide 0.468.0 is vendored in `design/mockups/statistics-icons.js`; charts and icons require no network access.

| Field | Shows / existing source mapping |
| :--- | :--- |
| `statistics-screen` | Statistics heading, sample date and approval status; `tab-statistics` |
| `statistics-records` | All-time, monthly and daily record groups; `stats-alltime`, `stats-monthly`, `stats-daily` |
| `record-ath` | Snapshot all-time high value, date and snapshot source; `athValue`, `athDate` |
| `record-ath-age` | Days since snapshot ATH with its date; `daysFromATH` |
| `record-ath-drawdown` | Current value distance from snapshot ATH in percent and PLN; `drawdownPct`, `drawdownDiff` |
| `record-profit` | Highest value minus invested with date; `maxSpread`, `maxSpreadDate` |
| `record-transactions` | Six-month moving average transactions per month, absolute change and previous six-month average; `avg6`, `changeSub` |
| `record-best-month` | Best monthly net gain with month; `bestMonthGain`, `bestMonth` |
| `record-worst-month` | Worst monthly net gain with month; `worstMonthGain`, `worstMonth` |
| `record-month-turnover` | Highest monthly gross transaction turnover with month; `bestTurnoverVal`, `bestTurnoverMonth` |
| `record-best-day-pct` | Best daily return with date; `bestDayPct`, `bestDayPctDate` |
| `record-worst-day-pct` | Worst daily return with date; `worstDayPct`, `worstDayPctDate` |
| `record-best-day-pln` | Best daily net gain with date; `bestDayPLN`, `bestDayPLNDate` |
| `record-worst-day-pln` | Worst daily net gain with date; `worstDayPLN`, `worstDayPLNDate` |
| `record-day-turnover` | Highest daily gross transaction turnover with date; `bestDayVal`, `bestDay` |
| `statistics-benchmarks` | Monthly portfolio returns and eight comparisons; `BENCHMARK_COLS`, `_buildPortfolioMonthlyPeriods` |
| `statistics-benchmark-wins` | Wins and comparable-month counts for each benchmark; unavailable observations excluded |
| `statistics-benchmark-rows` | WIG, WIG20, mWIG40, sWIG80, S&P 500, NASDAQ, DAX, MSCI World returns, signed percentage-point differences and unavailable data; mobile disclosure per month |
| `statistics-underwater` | Underwater lake exploration; existing underwater accordion |
| `statistics-underwater-wallet` | Independent lake wallet selection; `underwater-lakes-portfolio-btns` |
| `statistics-lake-selector` | Select individual historical underwater periods by dropdown or clicking the valuation chart, with peak, trough, recovery or ongoing state |
| `statistics-lake-detail` | Selected lake peak/trough/recovery dates, depth and duration |
| `statistics-unit-chart` | Local SVG unit-price and high-water-mark time series, date/value inspection; `underwater-path-chart` |
| `statistics-drawdown-chart` | Local SVG selected-lake drawdown percent series with two observations of context on each side and independent keyboard date/value inspection; `underwater-lakes-chart`, `_selectedLakeDetailMetrics` |
| `statistics-deepest` | Deepest all-time lake depth, peak/trough/recovery dates and duration; `uwl-deepest-value`, `uwl-deepest-meta` |
| `statistics-longest` | Longest all-time lake duration, depth, peak/trough/recovery dates; `uwl-widest-value`, `uwl-widest-meta` |
| `statistics-underwater-range` | ALL / 3Y / 1Y / YTD valuation-path range; independent of all-time lake metrics and explicitly labelled selected-lake detail dates; `underwater-lakes-range-btns` |
| `statistics-heatmap` | Monthly return matrix and monthly averages; existing heatmap accordion |
| `statistics-heatmap-wallet` | Independent heatmap wallet selection; `heatmap-portfolio-btns` |
| `statistics-heatmap-unit` | Percent Modified Dietz return or PLN net gain; independent toggle; `heatmap-metric-btns` |
| `statistics-heatmap-values` | Year/month cells, signed returns or net gains and unavailable months |
| `statistics-monthly-averages` | Arithmetic calendar-month average in the selected unit, available observations only |
| `statistics-snapshots` | Monthly/daily snapshot disclosure; `refreshSnapshotTable` |
| `statistics-snapshot-wallet` | Independent snapshot wallet selection; `stats-snap-portfolio-btns` |
| `statistics-snapshot-frequency` | Monthly or daily periods; `stats-snap-granularity-btns`, `_buildPortfolioMonthlyPeriods`, `_buildPortfolioDailyPeriods` |
| `statistics-snapshot-values` | Date/month, ending portfolio value, invested capital, period net gain, period return and ending XIRR; missing XIRR is unavailable |
| `statistics-context-help` | Keyboard/pointer-accessible definitions for ATH versus HWM, Dietz, benchmark pp/wins, heatmap averages and XIRR |
| `statistics-empty` | Standard four-part empty history state with sample recovery action |
| `statistics-loading` | Shared candle loader; no alternate spinner |

## Appendix G. Screen Registry: Transactions

Approved mockup: `design/mockups/transactions.html` (2026-11-03, D-008, D-053).
Implemented in `src/index.html`, `src/styles/transactions.css` and the existing
`src/scripts/transactions.js`. Production still reads through
`LedgerTransactions`, applies its existing validation and save handlers, and
never uses the mockup's sample values. The mockup's local editor is illustrative
only. The implementation does not add import, recalculation or email flows.
Turnover retains the existing Buy/Sell absolute-value convention. KPI counts
include all rows. Ledger filters do not change global KPI, calendar or chart
totals.

The calendar retains deposit/withdrawal markers and keyboard-accessible active
days. Day details can set the ledger's date range. All table columns remain
available on desktop; compact mobile rows keep date and wallet in the asset
summary, with existing inline edit behavior and validation. Automatic cash rows
cannot be edited. The value range is keyboard accessible and the filter bar
validates reversed date ranges. Tables paginate the existing filtered list; no
rows are discarded.
Price, commission and signed transaction values remain explicit PLN amounts.
Local Lucide icons reuse `statistics-icons.js`; the illustrative chart is SVG.

| Field | Shows / existing source mapping |
| :--- | :--- |
| `transactions-screen` | Transactions title and explicit sample/approval state; `tab-transactions` |
| `transactions-summary` | Turnover summary independent of ledger filters; `renderSummary` |
| `transactions-month-turnover` | Current sample month Buy/Sell turnover and transaction count; `tx-month-value`, `tx-month-sub` |
| `transactions-ytd-turnover` | Sample-year turnover and count; `tx-ytd-value`, `tx-ytd-sub` |
| `transactions-total-turnover` | All-time turnover and total count; `tx-total-value`, `tx-total-sub` |
| `transactions-activity` | Activity section; `tx-activity-card` |
| `transactions-activity-year` | Calendar year selector; `cal-year-tabs` |
| `transactions-calendar` | Day activity, relative turnover intensity and day selection; `tx-calendar` |
| `transactions-calendar-legend` | Less/more turnover plus deposit/withdrawal markers; `cal-legend` |
| `transactions-turnover-chart` | Monthly Buy/Sell turnover in PLN; `txTurnoverChart` |
| `transactions-history` | Ledger section; `tx-history-card` |
| `transactions-filtered-summary` | Filtered row count and signed net value; `tx-summary` |
| `transactions-filters` | Combined, independent ledger filters; `applyFilters` |
| `transactions-filter-asset` | Asset name/ticker search; `f-asset` |
| `transactions-filter-wallet` | Wallet filter; `f-wallet` |
| `transactions-filter-date-from` | Inclusive start date; `f-date-from` |
| `transactions-filter-date-to` | Inclusive end date; `f-date-to` |
| `transactions-filter-operation` | Buy/Sell/Dividend/Deposit/Withdrawal/Extra Cost/Spin-off checkboxes; `op-checkboxes` |
| `transactions-filter-value` | Signed PLN minimum/maximum; `value-slider` |
| `transactions-date-shortcuts` | Today, this week and this month, relative to the sample date |
| `transactions-ledger` | Date, operation, asset, wallet, units, price, commission, signed value and edit/automatic status; `tx-table`, `tx-body` |
| `transactions-pagination` | 12-row pages without discarding filtered observations |
| `transactions-empty` | Four-part no-results state with clear-filters action |
| `transactions-loading` | Shared candle loader; no alternative spinner |
| `transactions-edit` | Local sample date/asset/units/price/commission/value edit, cash restrictions and numeric validation; `handleTransactionSave` |
| `transactions-day-detail` | Day transactions, turnover total, full values and show-in-ledger action; `openDayModal` |

## Appendix H. Screen Registry: Diary

Approved mockup: `design/mockups/diary.html`, approved under D-008 and active
D-054. The prototype uses deterministic local records only; it does not call
Diary APIs or write to the real localStorage key. Production is implemented in
`src/js/diary.js` and mounted at `#diary-app-root`, using the existing API and
local fallback semantics. Production browser regressions are in
`tests/test_diary_production_browser.py`. The implementation preserves the
desktop master-detail model and the mobile single-column drill-down prescribed
by Section 3.

| Field | Shows / existing source mapping |
| :--- | :--- |
| `diary-screen` | Coping Diary heading and live summary counts; `tab-diary`, `diary-app-root`, `.diary-overview` |
| `diary-ledger` | Conviction notes sorted by active/held status and update date; `.diary-ledger-list`, `sortForLedger` |
| `diary-ledger-search` | Text, asset and tag search; `diary-ledger-filter`, `filteredNotes` |
| `diary-open-checklist-filter` | Only notes with unchecked follow-ups; `diary-filter-unchecked` |
| `diary-tag-filters` | Tag quick filters and counts; `diary-tags-cloud` |
| `diary-ledger-empty` | No-entry or no-match recovery state; `diary-ledger-empty` |
| `diary-focus-sheet` | Selected note and active/inactive status; `diary-detail`, `diary-active-toggle` |
| `diary-note-text` | Editable note body, extracted tags and linked asset mentions; `diary-focus-note`, `_renderDiaryMentions` |
| `diary-linked-assets` | Tickers mentioned in the selected note; `_renderDiaryMentions` |
| `diary-hypothesis` | Why buy, exit plan and risk factors; `diary-why-buy`, `diary-exit-plan`, `diary-risk-factors` |
| `diary-checklist` | Dated follow-ups, due-state and open/completed state; `diary-checklist`, `diary-add-check` |
| `diary-running-notes` | Timestamped comments and add-comment flow; `coping-chat-log`, `diary-chat-input` |
| `diary-composer` | Accessible new ticker/topic sheet and note creation; `diary-compose`, `diary-compose-backdrop`, `diary-new-ticker`, `diary-new-text` |
| `diary-mobile-back` | Return from Focus Sheet to the ledger on phones; `diary-detail-back`, `data-mobile-detail` |
| `diary-loading` | Existing loading behavior while records resolve |

## Appendix I. Screen Registry: Retirement

Approved mockup: `design/mockups/retirement.html` (2026-12-04, D-008, active D-057). Implemented in `src/index.html` and `src/styles/retirement.css`; the existing Retirement renderer and calculation engine remain authoritative. Preserves saved plans, validation and API behavior. The shared Shell and Market ticker fields from Appendix A also apply.

| Field | Shows / existing source mapping |
| :--- | :--- |
| `retirement-screen-heading` | Screen title, explanation and sample disclosure |
| `retirement-plan-list` | Saved plans and selectable scenario previews; `retirement-plan-list` |
| `retirement-create-btn` | New plan action |
| `retirement-plan-actions` | Preview, save and delete current plan |
| `retirement-warning` | Validation and projection warning state |
| `retirement-hero` | Projected amount, plan status, time to retirement and success probability |
| `retirement-forecast-chart` | Historical actuals, median projection, confidence range and retirement transition marker |
| `retirement-chart-ranges` | All, 10Y, 5Y, 3Y and 1Y chart ranges |
| `retirement-chart-controls` | Linear/log scale, Y zoom, Y pan, fit-all and focus-actuals actions |
| `retirement-chart-notes` | Projection and Monte Carlo interpretation notes |
| `retirement-outcome-summary` | Current, transition and final value; duration; spending; Monte Carlo confidence; target-age result and history coverage |
| `retirement-core-assumptions` | Plan name, birth date, investing start, retirement age, monthly investment, pre/post-retirement growth and monthly spending |
| `retirement-target-age` | Longevity target age |
| `retirement-advanced-assumptions` | Initial amount, spending growth, fees, Monte Carlo toggle/sample count and volatility inputs |
| `retirement-scenario-assumptions` | Income streams, one-time events, spending phases, return phases and notes |
| `retirement-plan-save-status` | Save/preview feedback without persistence in the mockup |
| `retirement-empty-state` | No saved plan state and create-plan action |
| `retirement-create-empty` | Entry point to create the first scenario |

## Appendix J. Screen Registry: Achievements

Approved mockup: `design/mockups/achievements.html` (2026-12-04, D-008, active D-058). Implemented in `src/achievements.html`, `src/styles/achievements.css` and the existing `src/scripts/achievements.js`. Production continues to use its existing XP, streak, milestone, badge, filter, monthly recap and detail-sheet behavior; the mockup remains deterministic and local-only. The shared Shell and Market ticker fields from Appendix A also apply.

| Field | Shows / existing source mapping |
| :--- | :--- |
| `achievements-heading` | Screen title, explanatory copy and current level |
| `achievements-xp-progress` | Current XP, level, next level, progress and threshold |
| `achievements-xp-breakdown` | XP by contributions, milestones, goals and check-ins |
| `achievements-streaks` | Contribution, check-in, withdrawal-free and goal streaks with current/best/next values |
| `achievements-milestone-timelines` | Investment, portfolio, goal, monthly-best and resilience milestones |
| `achievements-badge-filters` | All, unlocked and in-progress filters with counts |
| `achievements-badge-grid` | Unlocked and locked badges, tier and progress |
| `achievements-badges` | Badge collection section and unlocked count |
| `achievements-monthly-recap` | Active streak summary, new badges, XP and monthly commentary |
| `achievements-detail-sheet` | Badge or streak description, tier, unlock/progress state and next requirement |
| `achievements-celebration` | Existing badge-unlock celebration surface |
| `achievements-empty-state` | First-achievement recovery state |

## Appendix K. Screen Registry: Sign In

Approved mockup: `design/mockups/sign-in.html` (2026-12-14, D-008, active D-059). Implemented in `src/auth.html`, `src/styles/daily-roast.css` and `src/scripts/daily-roast.js`. This is a public authentication screen, not an authenticated app view, so it intentionally does not inherit the signed-in navigation shell. Preserve existing Cognito login, account creation, verification and password-reset flows; the illustration is decorative and must not collect or submit credentials.

| Field | Shows / existing source mapping |
| :--- | :--- |
| `signin-illustration` | Espresso and sequential candlestick illustration |
| `signin-wordmark` | Official Roastfolio wordmark and logo asset |
| `signin-candlestick-canvas` | Candles draw from espresso, followed by trend channel and resistance |
| `signin-headlines` | Rotating brand copy with manual selection |
| `signin-animation-control` | Pause/play animation control |
| `signin-form` | Existing sign-in form and authentication state |
| `signin-welcome` | Welcome heading |
| `signin-email-label` | Email label |
| `signin-email` | Existing account email input |
| `signin-password-label` | Password label |
| `signin-password` | Existing password input and reveal control |
| `signin-forgot` | Existing forgot-password navigation |
| `signin-submit` | Existing authentication submit action |
| `signin-signup` | Existing create-account navigation |
| `signin-theme-control` | Theme toggle honoring the saved app preference |
| `signin-footer` | Financial disclaimer, TOMINEX attribution and release links |

## Appendix L. Screen Registry: Yearly

Approved mockup: `design/mockups/yearly.html` (D-008, active D-060), with approved revision in `design/previews/yearly-review-v2.html` and the additional interactions specified in D-061. Implemented in the History / Summaries view using the authenticated yearly-wrap API. Annual TWR comes from portfolio unit prices; missing monthly/quarterly observations remain unavailable. Benchmark comparisons use native currencies and actual quote dates; the selected benchmark spread is expressed in percentage points. Contributions reconcile nominal change and do not represent holding returns. BUY + SELL turnover is volume, and cash flows remain separate from return. Partial years disclose the as-of date and compare prior periods through like-for-like dates. Commentary uses deterministic factual templates. The locally rendered poster hides PLN amounts by default; identity and holdings are never included.

| Field | Shows / existing source mapping |
| :--- | :--- |
| `yearly-return` | Annual time-weighted return and observed date boundary |
| `yearly-nominal-change` | Nominal PLN change, separate from TWR |
| `yearly-cash-flows` | Net external deposits and withdrawals |
| `yearly-monthly-returns` | Calendar-month TWR values, retaining null gaps |
| `yearly-quarterly-story` | Quarterly TWR and deterministic scenario commentary |
| `yearly-contributions` | Holding-level PLN contributions plus cash/unattributed residual |
| `yearly-drawdown` | Dated drawdown from running unit-price high and year-end state |
| `yearly-ath-events` | Count and dates of observed performance highs |
| `yearly-trading-activity` | BUY/SELL counts, settled totals and turnover volume |
| `yearly-market-context` | Portfolio TWR, benchmark returns, spread, currencies and quote dates |
| `yearly-prior-years` | Prior-period TWR and drawdown through like-for-like dates |
| `yearly-private-poster` | Local percentage-only PNG; excludes identity, holdings and amounts |
