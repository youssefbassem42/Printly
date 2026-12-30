# Printly: fixes to run next

This prompt is the result of a full QA pass on the `services` branch, run on Python 3.12 with the app actually started and a complete order plus both image services walked end to end.

Work in the order given. Run the full test suite after every item. Keep the four-layer import rules, the domain purity rules, and integer piasters.

## Already fixed: do not redo

These five are done in the patch `printly-qa-fixes.patch`, with five regression tests in `tests/interface/test_qa_fixes.py`. If the patch is already applied, skip to the next section.

1. `grid-v2` accepted a zero or negative quantity, which produced zero sheets and then a `ZeroDivisionError`, so the services screens returned 500. Fixed by validating every item quantity in `_impose_grid_v2`.
2. Every screen printed an empty `رقم الطلب: — العميل: —` header. Fixed in `base.html` and in `_screen_context`.
3. Board dates rendered as `ديسمبر 30, 2026, 12:28 م`. Now `30 ديسمبر 2026، 12:28 م`.
4. No upper bound on service size: 100000 copies meant 6250 pages and a hung screen. Now capped at 5000 copies, 300 images and 500 sheets, each with an Arabic message.
5. The patch also adds the five tests covering the above.

## Phase 1: print output

6. Today the print file is one page per sheet. A 150 card order produced 9 pages. Change it to at most two pages: one page with a full sheet, and one page with the remainder only when the quantity does not divide evenly. The print screen must state the copy count in Arabic, for example: اطبع الصفحة الأولى 8 مرات، والصفحة الثانية مرة واحدة. Apply the same rule to the single image service. The multi image service keeps one page per sheet, because its pages differ.

7. Store the copy count on the imposition run so the print screen and the record agree, and so a reprint uses the same number.

## Phase 2: card data and templates

8. Card data is still three fixed fields, name, date and phone, for every card type. Replace it with fields defined per template: each field has a name, an Arabic label, a type, whether it is required, and, when the template renders the card itself, a position, font size and alignment. Seed a default field set per card type and let the owner edit it.

9. Religion belongs on the order, required for weddings and funerals, with two values. It selects the field set and the phrase text the template uses. Do not hardcode any religious wording: keep the phrase text as editable template content and mark it in the settings screen for the owner to confirm.

10. Add the template step before card data: the operator picks the design the customer chose, from the active templates of that card type, with a thumbnail. A template is either rendered by the app from its fields, or supplied as a finished file the owner exports from Photoshop.

11. Reorder the wizard to customer, card type, template, card data, quantity and paper and price on one screen, preview, approve, print, delivered. Keep the step counter honest after the change.

12. The preview screen must show the composed card, not three lines on a white page.

## Phase 3: portability and records

13. File paths are stored absolute. A record created on one machine points at a directory that does not exist on another, so moving the data folder to the shop PC breaks every old order and service run. Store paths relative to `SHOP_FILES_DIR` and resolve them at read time. Add a test that moves the data directory and still opens an old print file.

14. Service output filenames use a timestamp down to the second, so two runs in the same second overwrite each other. Use the service run primary key or a uuid in the name.

15. The invoice prints dates as `2026-12-30`. Use the same Arabic format as the board, and add the shop phone and address from settings, since the customer keeps this paper.

## Phase 4: small ones

16. The paper picker shows the shop's cost per sheet to the operator. Keep it for the owner, and hide it for the operator, or label it clearly as سعر الورقة.

17. Add a visible maximum on the quantity field in the order flow, matching the same cap used by the services, so the limit is discovered before submitting.

## Tests

Add tests for: the two page print file with the copy count, the remainder page only when needed, fields per template, religion changing the field set, relative paths surviving a data directory move, and unique service filenames. Keep every existing test green.
