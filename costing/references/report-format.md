# Costing report

## Quote sheet (default deliverable, v1.4)

Every costing produces an HTML quote sheet, built with `scripts/quote.py` and `scripts/render_report.py` (see `calculator-contract.md`); never hand-write its numbers. Layout, fixed by the template `assets/quote-sheet.html`:

- **Tabs:** Summary, one tab per sub-assembly of the root (each its own printed A4 page), the root's own page when it has parts or operations of its own, then Basis. Quantity buttons switch every tab between the quoted batch sizes.
- **Build order:** each tab runs from components up: numbered steps, children before their parent; an assembly step names the steps it joins, e.g. "Insert, welded (1 + 2)". The tab's last step is the assembly itself, tagged "N per set" (per unit) next to its name when used more than once, and ends with total cost each, profit and sell each; no per-set row under it (the tab header and Summary roll-up carry the per-set money).
- **Each step:** isometric picture (`scripts/iso_view.py`, from STEP), a small nest thumbnail under it for laser parts (`nest.py --svg`; no picture without true STEP outlines), one table: PRODUCTION rows (Setup then Run per work centre), then MATERIAL (BIXL number, pcs/sheet, $/sheet) or COMPONENTS (step reference or "bought", qty, $ each).
- **Columns:** Operation · Work centre · Setup h / Parts per h · Labour rate · Overhead rate · $ each. One combined column: setup rows show hours, run rows show parts per hour, both without unit text.
- **Laser:** "Run Laser, incl. sheet load/unload"; the step's sub-line shows program seconds + handling share per part.
- **Summary:** sell/cost per unit, roll-up per sub-assembly × count, price-break table with sheets bought, design review of the customer's files (from `dfm_check.py`, via meta `review`), unpriced items.
- **Basis:** scenarios, notes, absorbed inspection and effective margin, and every costed line's basis (collapsed).
- **Adjustable (v1.6):** dashed input boxes for setup hours, parts per hour and operators on every production line, $/sheet per stock and the margin. Operators multiply the labour rate only (2 = two-man operation); work-centre rates are not editable on the page. A parts-per-hour edit is kept as a factor on the saved rate, so laser runs (handling share varies with batch size) scale at every quantity. The page rebuilds every line, total, sell and the price-break table from the saved factors; sheet counts and bought items stay fixed. Changed values turn amber, the Summary lists each change by part and operation (it prints), and Reset returns to the saved estimate. Changes are not saved; rerun `quote.py` when a change becomes the quote (set `pcs_per_h` or `setup_h`; for a two-man row replace `resource` with `hourly_rate` = 2 × labour + overhead and say so in `rate_basis`).

Check the page before sending: open it, step through every tab and quantity, look at every nest thumbnail and isometric, check mobile width has no sideways scroll and that print gives one A4 page per tab. Send it with SendUserFile. In chat give only: sell and cost per unit at each quantity (one short table), the sub-assembly split, and the few assumptions most likely to move the price. Use the Markdown tables below only when the user asks for the breakdown in chat.

# Chat breakdown (on request)

For every breakdown request, including brief follow-ups, show the full roll-up and a separate route table for each genuine Part and Assembly. Do not collapse routes into one operations table or omit Setup, Output / quantity, or Rate / unit price because the request is short. Reuse the earlier estimate's basis unless the user changes an input.

Use this section order: **Cost roll-up**, Part 1, further genuine parts if any, then Assembly. The roll-up gives a quick answer; the later tables show the calculation. A manufactured part or bought-complete component gets a numbered Part section. Loose hardware belongs to the stage that installs it, even if the drawing gives it a separate BOM item number. Give each detailed Part and Assembly exactly **one contiguous Markdown table** as its visible boundary. Use the **same five columns and one header row** throughout that table: Item, Setup, Output / quantity, Rate / unit price, Cost/part or Cost/assembly. Group rows display only bold **PROCESS** or **MATERIAL & HARDWARE** in the first column, with the other cells empty; the table row boundary supplies a line under each label. Do not introduce a second header with new column meanings halfway through. Process throughput goes in column 3 and hourly rate in column 4; sheet yield/hardware quantity goes in column 3 and $/sheet or $/pc in column 4. The final row of each Part table is a bold **TOTAL** label without repeating the Part number, and a bold value right aligned in the fifth cost column. For an Assembly with unpriced required costs, use **KNOWN-COST TOTAL** instead of implying a complete manufacturing total. When the breakdown is asked for in chat, present it as Markdown tables directly in chat. Markdown tables do not reliably support enlarged or text-underlined cells across chat clients, so use the table's horizontal row boundaries and bold group/total rows instead of inline HTML tags. Use a Markdown horizontal rule (`---`) between adjacent sections. Never leave a total as left-aligned prose or add a cost twice.

Lead with drawing/revision, batch quantity and AUD excluding GST. Use the tables below, omitting inapplicable rows. Distinguish per physical part from per completed assembly; keep installed child hardware within its owning stage. Process routes display forward operation order (OP10, OP20, OP30). Setups are included in process costs.

## Cost roll-up — read this first

Use a compact three-column table before any process detail. Show one row for each completed Part, one row for the direct Assembly addition, and separate rows for unresolved cost, known-cost subtotal, margin and provisional selling price. The explanatory middle column may show short arithmetic, but do not repeat every operation. For multiple parts, show one row per genuine part, each multiplied by its assembly quantity. The Assembly addition excludes completed Part costs. Sum only completed Part contributions plus Assembly addition to get the known-cost subtotal; the displayed Part and Assembly detail farther down is evidence, not another charge.

| Cost level | What is included | AUD/assembly |
|---|---|---:|
| Part 1 — support bracket | Process $… + sheet $… + installed studs $… | $… |
| Assembly addition | Weld/mark $… + weld nuts $… | $… |
| E-coat | Supplier charge pending | Unpriced |
| **Known-cost subtotal** | Part 1 + Assembly addition | **$…** |
| Nominal pricing margin, 28% | Based on known costs only | $… |
| **Provisional selling price** | Excludes unpriced E-coat | **$…** |

Use unrounded calculator figures for each roll-up total; rounded subamounts might differ by $0.01. When all rows are priced, label the manufacturing cost and final selling price without provisional qualifiers. Do not turn this into a second long BOM table. Include a short source/assumption note below the detailed Assembly tables, not inside the roll-up.

---

## Part 1 — name / part number

State quantity per assembly, material grade/thickness and make/buy status.

| Item | Setup | Output / quantity | Rate / unit price | Cost/part |
|---|---:|---:|---:|---:|
| **PROCESS** | | | | |
| OP10 Laser | … h × … setups | … pcs/h | $…/h | $… |
| OP20 Bend | … h × … setups | … pcs/h | $…/h | $… |
| OP30 Install studs | … h × … setups | … pcs/h | $…/h | $… |
| **MATERIAL & HARDWARE** | | | | |
| HA250 sheet, thickness, sheet dimensions | — | … pcs/sheet | $…/sheet | $… |
| M6 clinch studs | — | 2 pcs/part | $…/pc | $… |
| **TOTAL** | | | | **$…** |

The Part 1 TOTAL includes its process, raw material and owned hardware rows once. A bought-complete part has no invented process rows; show its purchase in the Material group. Repeat this structure for Part 2 only when a further actual part exists. For nested subassemblies, show genuine children before the parent and roll each child into its immediate parent once.

---

## Assembly — name / part number

| Item | Setup | Output / quantity | Rate / unit price | Cost/assembly |
|---|---:|---:|---:|---:|
| **PROCESS** | | | | |
| OP10 Weld seven nuts | … h × … setups | … assemblies/h | $…/h | $… |
| OP20 E-coat — supplier finish | — | — | — | $… or Unpriced |
| OP30 Drawing-required marking, if separate | … h × … setups | … assemblies/h | $…/h | $… |
| **COMPLETED PARTS & HARDWARE** | | | | |
| Part 1 — name, including its hardware | — | … parts/assembly | $…/part | $… |
| Part 2 — only if another real part exists | — | … parts/assembly | $…/part | $… |
| M6 weld nuts | — | 7 pcs/assembly | $…/pc | $… |
| Other assembly material — name, if applicable | — | … units/assembly | $…/unit | $… |
| **TOTAL** or **KNOWN-COST TOTAL** when items remain unpriced | | | | **$…** |
| Pricing margin dollars at 28% | | | | $… |
| **Final selling price** or **Provisional selling price, excluding unpriced items** | | | | **$…** |

---

Follow with one short line: Batch of Q — cost $…; nominal margin dollars $…; selling value $…. When the batch quantity is the provisional default, add one line: Per-assembly cost at 50 / 100 / 500 — $… / $… / $…. Use unrounded calculations for totals. Round displayed money to two decimals normally; show more precision only when needed to explain quantity multiplication. Selling price = cost/(1-margin), not cost×(1+margin); do not add a margin to child parts before rolling them into Assembly. For cost-only requests omit the margin and selling rows.

Margin: default to `rates.json` `default_gross_margin` (28%) unless the user specifies another margin or asks for cost only; set it through the calculator `gross_margin`.

Packing and dispatch (approved defaults): price packing labour separately on B54 `manual` at 240 finished assemblies/h, with 0.1 h setup once per batch. Show the priced root process row in Assembly. Remove overlap when measured production cycles already include packing. Keep routine inspection separate: provisionally use 15 s/assembly (240/h), zero setup, and `absorbed_in_margin: true` unless user data or special requirements dictate otherwise. Disclose its labour equivalent, total cost including inspection, dollars remaining after absorption and effective margin. Never retain the former combined inspection/packing allowance alongside separately priced packing. Cost special inspection explicitly. Do not add automatic identification or deburring charges; flag drawing-required work and disclose exclusions.

Dispatch defaults: exclude cartons; use one AUD30 pallet and AUD60 freight charge per batch, unless current user inputs or confirmed dispatch requirements override these budget assumptions. Allocate pallet and freight once per batch with separate `shared_batch` rows, divided by ordered quantity; never duplicate them on components. Show each charge in the finished part/Assembly table. Keep production rates and sheet price/yield job-specific. Laser output of 150 parts/hour applies to the reviewed bracket only, not the factory fallback.

## Summary mode

For summary mode: lead line (part/job, batch quantity, AUD ex GST), then one table with a row per Part showing its main contributors in short arithmetic (e.g. laser 2.94, bend 5.18, sheet 3.79), a row per bought hardware line, one Assembly addition row, bold **Cost** and bold **Selling price** (margin %) rows. Below it, at most four bullets: comparison with the previous batch/estimate if one exists, procurement (whole sheets and supplier MOQ outlay, combining parts that share one sheet spec), unpriced items, and the effective margin after absorbed inspection/packing. No per-Part tables. The totals must equal the full-report totals.

## Accounting and presentation checks

- Show setup, finished pcs/h and hourly rate on each priced process row. A supplier finish with a per-unit price has no internal machine rate; show its unit charge in the process cost cell and explain its supplier basis. Show "Unpriced" for unresolved costs, never zero.
- Show sheet grade, thickness, sheet dimensions, $/sheet, parts/sheet and calculated $/part on the raw material row. A sheet yield is an envelope estimate unless a true nest is available. Show hardware price **per piece**, quantity and extended cost. Do not show the sum of hardware as a fake unit price.
- Keep studs installed on a bracket within that bracket. Keep weld nuts installed during assembly in Assembly material beside the assembly weld process. The calculator may model hardware SKUs as buy children, but these do not become standalone numbered Part sections. Never duplicate hardware already rolled into a displayed part.
- Sum root-owned process/material costs plus immediate child rolled costs once. Do not sum every nested rolled total. Check every displayed part total against calculator BOM output and the Assembly subtotal against calculator per_assembly.
- Explain supplier minimum/batch fee allocations and any shared setup/co-nest costs briefly. Do not add setup a second time. Keep one-off tooling and whole-sheet/MOQ procurement outlay separate from recurring unit cost.
- When recurring costs remain unpriced, label margin and selling price provisional and based on known costs only. End with concise material/cycle assumptions, scrap/rework treatment, exclusions and unresolved supplier costs.

For a revised estimate, add:

| Changed item | Previous basis | Revised basis and reason | Cost change/assembly |
|---|---|---|---:|

Reconcile all row deltas to the manufacturing-cost change. Show margin change and selling-price change separately; do not call a selling-price difference a manufacturing-cost difference. Include setup and supplier-minimum effects. Keep added, removed, newly priced and newly unpriced rows visible. Compare one-offs separately. Never overwrite an assumption merely to match a target price.

Laser: report program throughput and per-sheet handling per `laser-timing.md`. Use 10 minutes total loading/unloading per whole sheet handled, inside the laser run row; expose actual/estimated sheet output and the per-part split. Never charge handling twice.
