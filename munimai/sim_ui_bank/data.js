// Synthetic, demo-only consented files. No real businesses or people.
// Source tags: COMPUTED (in code) · FROM DOCUMENT (authoritative pull) · STATED BY OWNER.
// Each file carries an `evidence` block the trust-layer inspectors verify against
// (bill arithmetic, GSTIN checksums, source reconciliation) so the Certificate of
// Assurance and the bank's proof table are computed, never asserted.
window.UNLOCK_FEE = 500;

// one clean, arithmetically-consistent supplier bill (base 10000 + 18% GST)
function _bill(inv, gstin) {
  return { id: inv, party: "Suguna Pulp & Paper", invoice_no: inv, date: "2026-11-18",
    items: [{ desc: "Uncoated paper roll 250gsm", qty: 40, rate: 1250 }], base: 50000, gst_rate: 12, gst: 6000, total: 56000, gstin: gstin };
}

window.FILES = [
  {
    id: "KA-BLR-0412", trade: "Paper plate manufacturing", tradeKey: "manuf",
    owner: "Kavitha Paper Plates", district: "Bengaluru", area: "Peenya Industrial Area",
    need: 450000, needLabel: "raw paper rolls + new die", ticket: "1-10L",
    trust: "verified", expiryDays: 71,
    demand: { label: "seasonal", own: "big spikes Oct–Mar (weddings/festivals), lull Jun–Aug", market: "+7% biodegradable-tableware CAGR (India)", source: "illustrative" },
    sources: [
      { name: "Udyam registration", mu: "UDYAM-KR-03-0048721", tag: "ver", icon: "badge-check" },
      { name: "PAN + GSTIN", mu: "GSTIN 29ABCDE1234F1ZW", tag: "ver", icon: "file-check" },
      { name: "Bank statement (Account Aggregator)", mu: "24 months · consented pull", tag: "ver", icon: "landmark" },
      { name: "Credit bureau (licensed partner)", mu: "Commercial score 731", tag: "ver", icon: "gauge" }
    ],
    figures: [
      { k: "Avg monthly inflow", v: "₹2,80,000", st: "comp" },
      { k: "Avg monthly margin", v: "24%", st: "comp" },
      { k: "Demand pattern (24 months)", v: "Seasonal · festival peaks", st: "comp" },
      { k: "GST filed, last 4 qtrs", v: "On time", st: "doc" },
      { k: "Existing EMIs", v: "₹8,500/mo", st: "doc" },
      { k: "Intended use", v: "Raw paper rolls + new die", st: "own" }
    ],
    schemes: ["MUDRA Kishore", "PM Vishwakarma", "CGTMSE collateral-free"],
    evidence: {
      identity: { udyam: "UDYAM-KR-03-0048721", pan: "ABCDE1234F", gstin: "29ABCDE1234F1ZW" },
      bills: [_bill("INV-9041", "29CDEFG5678G1ZS"), _bill("INV-9042", "29CDEFG5678G1ZS")],
      aa: { avg_monthly_inflow: 280000, emi_debits_monthly: 8500 },
      ledger: { avg_monthly_inflow: 280000, avg_monthly_margin_pct: 24 },
      gst: { last4_on_time: true, late_filings: 0 },
      bureau: { score: 731 }
    }
  },
  {
    id: "KA-BLR-0388", trade: "Kirana store", tradeKey: "kirana",
    owner: "Ravi Provisions", district: "Bengaluru", area: "Yelahanka",
    need: 500000, needLabel: "inventory + cold storage", ticket: "1-10L",
    trust: "verified", expiryDays: 54,
    demand: { label: "steady", own: "inflow broadly flat", market: "kirana retail ~+6% demand growth", source: "illustrative" },
    sources: [
      { name: "Udyam registration", mu: "UDYAM-KR-03-0022345", tag: "ver", icon: "badge-check" },
      { name: "PAN + GSTIN", mu: "GSTIN 29CDEFG5678G1ZS", tag: "ver", icon: "file-check" },
      { name: "Bank statement (Account Aggregator)", mu: "9 months · consented pull", tag: "ver", icon: "landmark" },
      { name: "Credit bureau (licensed partner)", mu: "Commercial score 701", tag: "ver", icon: "gauge" }
    ],
    figures: [
      { k: "Avg monthly inflow", v: "₹4,10,000", st: "comp" },
      { k: "Avg monthly margin", v: "11%", st: "comp" },
      { k: "GST filed, last 4 qtrs", v: "On time", st: "doc" },
      { k: "Existing EMIs", v: "None", st: "doc" },
      { k: "Intended use", v: "Stock + 1 chiller", st: "own" }
    ],
    schemes: ["MUDRA Tarun", "CGTMSE (collateral-free)"],
    evidence: {
      identity: { udyam: "UDYAM-KR-03-0022345", pan: "CDEFG5678G", gstin: "29CDEFG5678G1ZS" },
      bills: [_bill("RV-2001", "29EFGHI9012H1ZS")],
      aa: { avg_monthly_inflow: 410000, emi_debits_monthly: 0 },
      ledger: { avg_monthly_inflow: 410000, avg_monthly_margin_pct: 11 },
      gst: { last4_on_time: true, late_filings: 0 },
      bureau: { score: 701 }
    }
  },
  {
    id: "KA-BLR-0401", trade: "Food cart", tradeKey: "food",
    owner: "Meena Chaats", district: "Bengaluru", area: "Jayanagar",
    need: 90000, needLabel: "equipment", ticket: "<1L",
    trust: "indicative", expiryDays: 88,
    demand: { label: "seasonal", own: "peaks on weekends and festivals", market: "street-food segment +12% CAGR", source: "illustrative" },
    sources: [
      { name: "Udyam registration", mu: "UDYAM-KR-03-0033345", tag: "ver", icon: "badge-check" },
      { name: "PAN", mu: "PAN EFGHI9012H", tag: "ver", icon: "file-check" },
      { name: "Bank statement (Account Aggregator)", mu: "UPI inflow · 6 months", tag: "ver", icon: "landmark" },
      { name: "Credit bureau", mu: "Thin file — no score yet", tag: "ind", icon: "gauge" }
    ],
    figures: [
      { k: "Avg monthly inflow", v: "₹62,000", st: "comp" },
      { k: "Avg monthly margin", v: "31%", st: "comp" },
      { k: "GST", v: "Below threshold", st: "doc" },
      { k: "Existing EMIs", v: "None", st: "doc" },
      { k: "Intended use", v: "Griddle + cart", st: "own" }
    ],
    schemes: ["PM SVANidhi", "MUDRA Shishu"],
    evidence: {
      identity: { udyam: "UDYAM-KR-03-0033345", pan: "EFGHI9012H", gstin: "" },
      bills: [_bill("MC-3001", "29GHIJK3456J1Z4")],
      aa: { avg_monthly_inflow: 62000, emi_debits_monthly: 0 },
      ledger: { avg_monthly_inflow: 62000, avg_monthly_margin_pct: 31 },
      gst: { last4_on_time: true, late_filings: 0 },
      bureau: null
    }
  },
  {
    id: "KA-BLR-0377", trade: "Carpentry", tradeKey: "manuf",
    owner: "Anand Woodworks", district: "Bengaluru", area: "Peenya",
    need: 800000, needLabel: "machinery", ticket: "1-10L",
    trust: "verified", expiryDays: 40,
    demand: { label: "growing", own: "order book rising steadily", market: "+8% furniture-demand growth", source: "illustrative" },
    sources: [
      { name: "Udyam registration", mu: "UDYAM-KR-03-0044345", tag: "ver", icon: "badge-check" },
      { name: "PAN + GSTIN", mu: "GSTIN 29GHIJK3456J1Z4", tag: "ver", icon: "file-check" },
      { name: "Bank statement (Account Aggregator)", mu: "18 months · consented pull", tag: "ver", icon: "landmark" },
      { name: "Credit bureau (licensed partner)", mu: "Commercial score 768", tag: "ver", icon: "gauge" }
    ],
    figures: [
      { k: "Avg monthly inflow", v: "₹6,90,000", st: "comp" },
      { k: "Avg monthly margin", v: "18%", st: "comp" },
      { k: "GST filed, last 4 qtrs", v: "On time", st: "doc" },
      { k: "Existing EMIs", v: "₹14,500/mo", st: "doc" },
      { k: "Intended use", v: "CNC router", st: "own" }
    ],
    schemes: ["PMEGP", "Stand-Up India"],
    evidence: {
      identity: { udyam: "UDYAM-KR-03-0044345", pan: "GHIJK3456J", gstin: "29GHIJK3456J1Z4" },
      bills: [_bill("AW-4001", "29IJKLM7890K1Z9")],
      aa: { avg_monthly_inflow: 690000, emi_debits_monthly: 14500 },
      ledger: { avg_monthly_inflow: 690000, avg_monthly_margin_pct: 18 },
      gst: { last4_on_time: true, late_filings: 0 },
      bureau: { score: 768 }
    }
  },
  {
    id: "KA-MYS-0120", trade: "Handloom", tradeKey: "manuf",
    owner: "Saraswati Silks", district: "Mysuru", area: "Vijayanagar",
    need: 250000, needLabel: "raw silk", ticket: "1-10L",
    trust: "verified", expiryDays: 63,
    demand: { label: "volatile", own: "sales swing with export orders", market: "handloom demand uneven across quarters", source: "illustrative" },
    sources: [
      { name: "Udyam registration", mu: "UDYAM-KR-15-0055345", tag: "ver", icon: "badge-check" },
      { name: "PAN + GSTIN", mu: "GSTIN 29IJKLM7890K1Z9", tag: "ver", icon: "file-check" },
      { name: "Bank statement (Account Aggregator)", mu: "12 months · consented pull", tag: "ver", icon: "landmark" },
      { name: "Credit bureau (licensed partner)", mu: "Commercial score 725", tag: "ver", icon: "gauge" }
    ],
    figures: [
      { k: "Avg monthly inflow", v: "₹2,30,000", st: "comp" },
      { k: "Avg monthly margin", v: "26%", st: "comp" },
      { k: "GST filed, last 4 qtrs", v: "On time", st: "doc" },
      { k: "Existing EMIs", v: "None", st: "doc" },
      { k: "Intended use", v: "Raw silk + dyes", st: "own" }
    ],
    schemes: ["PM Vishwakarma", "MUDRA Kishore"],
    evidence: {
      identity: { udyam: "UDYAM-KR-15-0055345", pan: "IJKLM7890K", gstin: "29IJKLM7890K1Z9" },
      bills: [_bill("SS-5001", "29KLMNO2345L1ZD")],
      aa: { avg_monthly_inflow: 230000, emi_debits_monthly: 0 },
      ledger: { avg_monthly_inflow: 230000, avg_monthly_margin_pct: 26 },
      gst: { last4_on_time: true, late_filings: 0 },
      bureau: { score: 725 }
    }
  },
  {
    id: "KA-HUB-0067", trade: "Auto repair", tradeKey: "services",
    owner: "Imran Motors", district: "Hubli", area: "Gokul Road",
    need: 600000, needLabel: "lift + tools", ticket: "1-10L",
    trust: "verified", expiryDays: 49,
    demand: { label: "growing", own: "repeat servicing rising", market: "+10% vehicle-service demand", source: "illustrative" },
    sources: [
      { name: "Udyam registration", mu: "UDYAM-KR-09-0066345", tag: "ver", icon: "badge-check" },
      { name: "PAN + GSTIN", mu: "GSTIN 29KLMNO2345L1ZD", tag: "ver", icon: "file-check" },
      { name: "Bank statement (Account Aggregator)", mu: "15 months · consented pull", tag: "ver", icon: "landmark" },
      { name: "Credit bureau (licensed partner)", mu: "Commercial score 713", tag: "ver", icon: "gauge" }
    ],
    figures: [
      { k: "Avg monthly inflow", v: "₹3,40,000", st: "comp" },
      { k: "Avg monthly margin", v: "20%", st: "comp" },
      { k: "GST filed, last 4 qtrs", v: "On time", st: "doc" },
      { k: "Existing EMIs", v: "₹8,000/mo", st: "doc" },
      { k: "Intended use", v: "2-post lift", st: "own" }
    ],
    schemes: ["MUDRA Tarun", "CGTMSE (collateral-free)"],
    evidence: {
      identity: { udyam: "UDYAM-KR-09-0066345", pan: "KLMNO2345L", gstin: "29KLMNO2345L1ZD" },
      bills: [_bill("IM-6001", "29ABCDE1234F1ZW")],
      aa: { avg_monthly_inflow: 340000, emi_debits_monthly: 8000 },
      ledger: { avg_monthly_inflow: 340000, avg_monthly_margin_pct: 20 },
      gst: { last4_on_time: true, late_filings: 0 },
      bureau: { score: 713 }
    }
  }
];
