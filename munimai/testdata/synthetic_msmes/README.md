# Synthetic MSMEs for testing

Three made-up small businesses with 57 documents and a year of books, so the app can be tested without a real owner's data.

**Everything here is invented.** Every PDF and image carries a banner saying so. The GSTINs have the real format and check character, the Udyam and licence numbers follow the real patterns, but none belongs to a person or business. These are not government or bank documents and must not be presented as such. No Aadhaar number is used anywhere.

## The units

| Unit | Kind | Browser id (`X-Munim-Id`) | What it is good for testing |
|---|---|---|---|
| Lakshmi Tailoring and Boutique, Mysuru | Service, 4 staff | `synthetic-msme-lakshmi-tailoring` | One large buyer (about 60% of sales) who pays late: concentration, receivables, credit and readiness, PMEGP/MUDRA fit |
| Sri Ganesh General Stores, Hubballi | Trading (grocery), 6 staff | `synthetic-msme-sri-ganesh-stores` | Two planted problems in the books for the auditor; food-business compliance items |
| Annapurna Home Foods, Belagavi | Manufacturing (pickles, snacks), 9 staff | `synthetic-msme-annapurna-home-foods` | The assistant does not recognise "pickle making" as a sector, so the compliance check asks questions instead of guessing |

Each unit has 19 documents:

| Folder | Files |
|---|---|
| `certificates/` | Udyam registration, GST registration, PAN card (specimen), trade licence, and professional-tax enrolment or FSSAI |
| `invoices/` | 3 sales and 3 purchase tax invoices (4 PDFs; 2 photographed, tilted, blurred JPEGs for OCR) |
| `ledgers/` | 3 handwritten cash-book pages (JPEG, handwriting font, ruled paper) |
| `upi/` | A UPI statement for November (PDF, PhonePe-style layout with no brand logo) and 2 payment screens (PNG) |
| `bank/` | Account statement for mid-October to November |
| `gst/` | GSTR-3B acknowledgement for October, computed from the same books |

Beside each JPEG/PNG is a `.txt` with the text that was drawn on it (what OCR should read). `manifest.json` lists, per file, what the app should extract. `books.json` is the year of ledger entries (December 2025 to November 2026; amounts are tax-inclusive paise).

## Planted problems (Sri Ganesh only)

| Problem | Auditor rule that must find it |
|---|---|
| A purchase invoice entered twice | `duplicate_invoice`, critical |
| A purchase from a GST-registered supplier with no invoice number | `itc_no_invoice_no`, warning |

`eval/test_synthetic_msmes.py` runs the real auditor over `books.json` and asserts it finds exactly these. Lakshmi's books are clean.

## Use

```powershell
cd "D:\param shavak\project KS\munimai"
python -m testdata.synthetic_msmes.build        # (re)build the files; deterministic, same output every time
python -m scripts.seed_synthetic_msmes          # load the businesses, books, consent, chat facts and documents into the database
python -m scripts.seed_synthetic_msmes --reset  # remove them first, then load again
```

Then open the app and set the browser id of a unit (in the browser console: `localStorage.setItem("munim_id", "synthetic-msme-lakshmi-tailoring")`, then reload; or send the `X-Munim-Id` header) to act as that owner. To test real OCR, upload the images from the folders through the app; the loader stores the `.txt` text so seeding does not need the lab box.

The loader also marks recent sales paid, and the biggest buyer's as unpaid (so the receivables report has something to age), grants the loan-assessment consent for 90 days, and records what each owner "said" so sector, state and staff count are known.

## Limits

- Handwriting is a font on ruled paper, not a real hand; real handwritten pages will be harder to read.
- The "photographed" bills are clean PDFs made to look photographed (tilt, blur, noise, JPEG loss).
- The business ids are synthetic and flagged `is_synthetic`. The Lyzr document writer may send only these units (and the shared demo business); see `backend/agents/lyzr_docwriter.py`.
