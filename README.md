# TMScanner

Universal scanner application for Linux (Ubuntu/Debian).

**Developer:** Mahmut MİCOZKADIOĞLU  
**License:** MIT

## Features

- ADF (Auto Document Feeder) and Flatbed scanning
- Color, Grayscale, Black & White modes
- PDF, PNG, JPEG output
- Live preview with multi-page navigation
- Multi-language: 🇹🇷 Turkish · 🇬🇧 English · 🇩🇪 German · 🇫🇷 French · 🇪🇸 Spanish

## Installation

### Option 1 — .deb package
```bash
sudo dpkg -i tmscanner_3.0.0_all.deb
sudo apt-get install -f
```

### Option 2 — install script
```bash
git clone https://github.com/mahmutmicoz/tmscanner.git
cd tmscanner
chmod +x install.sh
./install.sh
```

### Option 3 — run directly
```bash
sudo apt install python3-pil python3-pil.imagetk imagemagick sane-utils
python3 tmscanner.py
```

## Requirements

- Ubuntu 22.04+ / Debian 11+
- Python 3.8+
- SANE-compatible scanner

## Document conversion (v2.3)

Choose **Dosya ekle / dönüştür** to import images or multiple TIF/TIFF files.
Every frame of a multi-page TIFF becomes a page, in file selection order.
Use the preview arrows to check pages, select an output format, then choose
**Dışa aktar**:

- **PDF**: all pages in one document; no ImageMagick PDF policy dependency.
- **TIFF**: all pages in one losslessly compressed TIFF, without resizing.
- **PNG / JPEG**: one image per page. Multiple pages produce files such as
  `belge_001.png`, `belge_002.png`, etc.; one page uses the chosen filename.

Pages remain available after export, so the same document can be saved in
another format. **Temizle** clears the working pages without deleting originals
or exported files. Importing does not require a connected scanner.

Run the updated application with `python3 tmscanner.py`.
Conversion checks: `python3 -m unittest discover -s tests -v`
(the PDF page-count check requires `pdfinfo` from `poppler-utils`).

## Automatic scanning and Turkish OCR (v2.4)

**Tara** automatically checks the ADF paper sensor. Loaded ADF pages take
priority; if the ADF is empty, the scanner uses the flatbed. This Brother
reports ADF paper presence over eSCL, but does not report document presence
on the glass. An empty glass can therefore still produce a blank scan.
If sensor information is unavailable, the application attempts ADF and
switches to flatbed only when the driver reports an empty feeder before any
page is scanned. Connection errors, jams and open covers are shown as errors.

**Tarama sonrası Türkçe metin çıkar** is enabled by default. After scanning,
each page is processed locally using Tesseract's Turkish language model.
Read the result in **Türkçe metin**, use **Metni kopyala**, or select **TXT**
and **Dışa aktar** to save UTF-8 text with page separators. You can also run
**Türkçe metin çıkar** on imported TIFF/image files. OCR failures keep the
scanned images available for export and retry.

OCR dependencies (already included in `install.sh`):

```bash
sudo apt install tesseract-ocr tesseract-ocr-tur
```

Default scanning uses 300 DPI. ADF processes up to the selected page limit
(default 100). If both ADF and glass contain documents, ADF is scanned first;
remove ADF documents before scanning the glass. OCR output should be checked
for recognition errors. See the [Tesseract command-line documentation](https://tesseract-ocr.github.io/tessdoc/Command-Line-Usage.html).

## Document workspace (v2.5)

- **Zoom:** wheel up/down over the page; **+**, **−**, **Sığdır**. Drag the
  enlarged page to pan, or use scrollbars. Zoom is anchored to the pointer.
  Only the visible portion is rendered; original image resolution is retained.
- **Pages:** click thumbnails to select; drag a thumbnail to reorder. Use
  **Sil**, **← Taşı**, **Taşı →**, **Geri al** / Ctrl+Z, or Ctrl+Y to redo.
- **Edit:** rotate left/right; **Kırp** and drag a rectangle, then **Uygula**.
  **Düzenle** also offers automatic cropping, skew correction, brightness and
  contrast. Edits create working copies and invalidate that page's OCR cache.
- **Blank pages:** **Boş sayfa** suggests pages for removal with confirmation;
  removal is undoable.
- **Searchable PDF:** choose **Aranabilir PDF**. The Turkish OCR layer is
  embedded in the PDF so its text can be searched and selected.
- **PDF import / merge / split:** import PDFs alongside TIFF/images. Select
  pages using **Ayarlar → Sayfalar**, for example `1-3,5`, then export a new PDF.
  PDF import rasterizes pages at the selected DPI; interactive PDF elements
  and original digital signatures are not preserved.
- **Output options:** **Ayarlar** sets the filename, page range, tags and
  original/small-file quality. Profiles include Turkish text, ID, color
  document and a smaller PDF for email. Filename suggestions use OCR text.
- **Print:** **Yazdır** opens a page preview with printer, copies, page range,
  fit-to-page/actual-size and optional duplex printing. Duplex depends on the
  printer. Submission goes through CUPS (`lp`); no print job starts by itself.
- **Cancel / recovery:** **İptal** stops external scan/OCR/export operations.
  Completed scan pages remain available. A recovery manifest is written in
  the working folder; reopening offers to resume the prior session.
- **Manual duplex:** **Belge → Elle çift taraflı sırala** interleaves a stack of
  fronts and backs, optionally reversing back order. It is undoable.
- **OCR correction:** **Düzenle → OCR metnini düzelt** shows the active page and
  editable text side by side. Corrections apply to TXT output; searchable PDF
  currently recognizes the page image again.
- **Archive:** saved outputs are indexed with OCR text, tags and date in a
  local SQLite database. **Belge → Arşivde ara** finds and opens documents.
- **Large documents:** preview keeps only one full-size page plus visible
  thumbnails in memory. PDF/TIFF export processes pixel data page by page.

### Google Drive, OneDrive and Dropbox

Open **Belge → Buluta yükle → Bağlantıları yönet**. The local `rclone config`
connection wizard opens in a terminal; add the desired provider (`drive`,
`onedrive`, `dropbox`) and sign in through the provider's browser authorization.
Return to the application and choose **Yenile**, select the connected account,
file and destination folder, then **Yükle**. The same dialog supports all three
providers. Files are uploaded only on that action; differing existing cloud
files are not overwritten (`--immutable`). Account credentials remain in
rclone's configuration rather than TMScanner's source, recovery or archive.

Provider setup: [Drive](https://rclone.org/drive/),
[OneDrive](https://rclone.org/onedrive/), [Dropbox](https://rclone.org/dropbox/).

Additional dependencies: `poppler-utils`, `cups-client`, `rclone`.
`install.sh` installs dependencies and copies all three Python modules.

Run all tests (GUI tests need a display):

```bash
python3 -m unittest discover -s tests -v
xvfb-run -a python3 -m unittest discover -s tests -v
```

### Copying OCR text (v2.5.1)

Click the Turkish text area to focus it. Select text and press **Ctrl+C**
(or Ctrl+Insert); **Ctrl+A** selects all displayed text. Right-click offers
Copy, Copy all text and Select all. With no selection, Ctrl+C copies the
available OCR text. The **Metni kopyala** button copies all OCR text without
page headings. The preview remains read-only.

### Preview layout (v2.5.2)

Page thumbnails now form a narrow vertical rail. One compact toolbar contains
zoom, fit, editing and printing; additional edit actions remain in **Düzenle**.
**Odak** / F11 hides the scan settings, page rail and header to enlarge the
workspace; **Geri dön** or Esc restores them. With **Sığdır** active, resizing
keeps the entire page visible. Zoom and drag-to-pan remain available.

## Turkish OCR quality (v2.6)

A bundled official `tessdata_best` Turkish model replaces the faster system
model when available. Processing remains local. Contrast normalization and
low-resolution upscaling are applied to temporary OCR copies; originals stay
unchanged. Available OCR modes:

- **Genel belge:** automatic layout with all document colors included.
- **Tek sütun / dilekçe:** one text block, suitable for simple column layouts.
- **Siyah metin / damga azalt:** favors dark printed text and lightens colored
  stamps. Colored writing, stamps, dates and signatures can be omitted by this
  mode; use General mode when these are required, and compare with the image.

Click **Türkçe metin çıkar** to reprocess existing pages with the selected mode.
Low-confidence OCR words appear yellow; long numeric strings appear blue for
review. Confidence is a model estimate, not an accuracy guarantee. No words or
numbers are guessed, corrected or removed by confidence filtering. Searchable
PDF also uses the best Turkish model, preserving the document image colors.
OCR text correction remains available in **Düzenle → OCR metnini düzelt**.

Model attribution and license: `ocr_models/SOURCE.json`, `ocr_models/LICENSE`.
Official references: [tessdata_best](https://github.com/tesseract-ocr/tessdata_best),
[image preparation](https://tesseract-ocr.github.io/tessdoc/ImproveQuality.html).

### Removing a working page (v2.6.1)

Select the page in the preview and use **Sayfayı çıkar**, or press Delete while
focused on the page/thumbnail. It is removed from the active document, OCR text,
export and print lists. Undo restores it. Removing the last page clears the
preview and disables export. Previously saved outputs remain unchanged.

In v2.6.2, clicking a thumbnail selects that page and shows a blue border and
check mark. The preview says which page is selected; the removal button includes
its number (for example **2. sayfayı çıkar**). Only that selected page is removed.

## Legal office archive (v3.0)

Open **Belge → Hukuk büro arşivi** to manage clients, legal matters and documents.
Create a client and matter, then archive the current scan or import existing
files. Originals are copied into a content-addressed repository; revisions,
quality review, duplicate detection, physical checkout/return, OCR search,
activity history and verified ZIP backup/restore are included.

This is a single-computer office pilot; application login, roles and a shared
server are future work. [Turkish user and architecture guide](docs/HUKUK_BURO_ARSIVI.md).
