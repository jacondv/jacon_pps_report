---
id: export
number: 11
title: Exporting PDF Reports
---
Once **Calculate** has run, click **Export PDF…** (<kbd>Ctrl</kbd>+<kbd>E</kbd>) on the toolbar and choose where to save. If there are no up-to-date results — never calculated, or the targets or visible clouds changed since — a **Calculation required** prompt appears: **OK** runs Calculate and then continues straight to saving the report, **Cancel** stops the export. The default filename is built from the Site and Job Name (as shown in the Properties dock), scan time and segment name (see [Opening a PLY File](#open-file)). If a PDF with the same name is still open in another program (e.g. a PDF viewer), a **File is open** warning appears: close the file and click **Retry**, or **Cancel** to stop the export without touching the file.

The generated report includes:

- A snapshot of the current 3D view (including any visible Notes/Annotations and the color legend).
- The full Calculate results table and thickness distribution.
- Project information: **Site**, **Job Name**, **Segment** (the scan number, e.g. `SCAN001` → 1) and **Date & Time**, read from the filename.
- The source PLY file path, printed at the bottom edge of the page.
- The set of segments that were visible at export time.

<div class="callout">
<strong>Editing the project information:</strong> in the <em>File Information</em> group of the Properties dock, click a field (Site, Job Name, Segment, Date &amp; Time), type the new value and press <kbd>Enter</kbd>. Edited fields are shown in <strong>bold</strong> and printed on the report instead of the value read from the filename; clearing a field brings the filename value back, and <strong>Reset from file name</strong> discards all edits. Edits can be undone (<kbd>Ctrl</kbd>+<kbd>Z</kbd>) and are saved in the project file. A field that could not be read from the filename (empty, <code>N/A</code> or <code>Unknown</code>) is highlighted in <strong>orange</strong>; exporting with such fields shows a <strong>Missing project information</strong> warning listing them — <strong>Yes</strong> exports anyway, <strong>Cancel</strong> stops so you can fill them in.
</div>

<div class="callout">
<strong>Automatically opening the report:</strong> go to <code>Settings &rarr; Preferences&hellip;</code>, section <em>PDF Export</em>, and toggle <strong>"Automatically open the report after exporting"</strong>. When enabled (the default), the PDF opens in your system's default PDF viewer immediately after export completes — no confirmation dialog is shown either way.
</div>

<div class="callout">
<strong>Customizing the report title and logo:</strong> go to <code>Settings &rarr; Preferences&hellip;</code>, section <em>Report</em>. Change <strong>Report title</strong> to replace the heading printed at the top of every exported PDF, and use <strong>Report logo &rarr; Browse&hellip;</strong> to pick your own image (PNG/JPG/SVG) instead of the default Jacon logo — click <strong>Reset</strong> to go back to the default. Both settings are saved per-user and apply to every report exported afterwards.
</div>
