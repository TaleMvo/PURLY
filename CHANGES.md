# What was fixed and improved

## Broken things that were fixed
1. **Database file was incomplete.** `database.sql` only had an unused `users` table,
   so the system crashed on every page. It now creates all 10 tables the app uses,
   plus a default admin login.
2. **Event photo upload never worked**: the upload form had no security (CSRF)
   token, so every upload was refused with "400 Bad Request".
3. **Member CSV import lost data**: the checked rows were stored in the browser
   cookie (4 KB limit), so imports of more than ~30 members silently imported
   nothing. Rows are now stored on the server.
4. **Logout links gave "405 Method Not Allowed"** on most pages (link instead of a form).
5. **Dead menu links**: "Finance" and "Settings" led to 404 pages. Settings now exists
   (change password, add/disable staff accounts); Finance was removed.
6. **Saving a member with empty fee/shares/farm-size boxes crashed** (MySQL rejects
   empty text in number columns).
7. **Edit-member error screen crashed** (missing value in the template).
8. **"Download physical form" link was broken** (`forms/membership-form.html` didn't
   exist), and the print button on the form only re-opened the page instead of printing.
9. **Products never showed a photo** on the website: there was no way to upload one,
   and the page looked in the wrong folder. Product photos can now be uploaded.
10. **Advertisement product name never showed** on the home page (query missing a join).
11. **Advertisement images could overwrite each other** (same file name) and weren't
    checked to be real images. They now get unique names and are verified.
12. **Deleting events left their photos on disk**; deleting a product with supply
    requests crashed. Both now clean up properly.
13. **Online applications accepted any phone number**, but registration later
    required a Ugandan mobile number, so those applicants could never be registered.
    The number is now checked when applying.
14. **Rate-limit and server errors broke the membership page's JavaScript** (HTML
    instead of JSON). Errors now come back as readable messages.
15. **Contact form depended on an outside service (Formspree)**. Messages are now
    saved in the system (new *Messages* page) and can optionally be emailed.
16. **Public forms expired after 1 hour** (CSRF time limit). Fixed.
17. A route was accidentally defined inside another function (dead code), a debug
    `print` ran on every dashboard load, `requirements.txt` listed unrelated packages
    (PyAutoGUI, pandas, numpy…), and a misspelled duplicate `requirments.txt` existed.
18. **App crashed at start if `.env` was missing.** It now uses XAMPP defaults and
    shows a clear "start MySQL in XAMPP" page if the database is off.

## Security note
The original `.env` contained a real Gmail app password. It was **not** included in
this copy. Whoever owns that Gmail account should revoke that app password
(Google Account → Security → App passwords) since it was shared in the zip.

## New interface
- One shared admin layout (sidebar with counts of waiting applications, supply
  requests and unread messages), one stylesheet instead of ~20 copied style blocks.
- Redesigned public website with the cooperative's real content and photos.
- Works on phones; fonts and icons are stored locally, so it looks right offline.
- Search/filters/pagination, CSV export of members, clearer messages after every action.
