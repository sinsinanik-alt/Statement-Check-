# StatementCheck — Zero-Cost Outreach Templates

Keep every message helpful, honest, and short. **Never drop a cold link** in Reddit threads—answer the question first, and only share the URL if they ask or in a DM.

---

## 1. Reddit (`r/Bookkeeping`, `r/Accounting`, `r/CPA`) — Problem-First Reply

**When to use:** Someone asks how to convert old PDF bank statements (past the bank's 12–24 month CSV limit) or complains about OCR misreading `3` vs `8` and breaking reconciliations.

**Reply template:**
> Quick tip if you're stuck with PDF-only months: if the PDF has selectable text (digital PDF, not a scan), you don't need full OCR—extracting the text coordinates directly is much cleaner.
>
> The biggest gotcha with any converter is a single misread digit throwing off your ending balance. Whatever tool you use, make sure you check `prev_balance + credit - debit == balance` on every row before importing into QBO/Xero, or you'll spend an hour hunting down a $10 difference.
>
> I actually helped put together a small zero-retention tool that parses digital PDFs, flags any row where the running balance doesn't reconcile so you can fix it inline, and exports QBO/Xero/Standard CSVs. Happy to share the link if you want to test it on a statement—no signup needed.

**If they say yes (or in DM):**
> Here's the link: `[YOUR_LIVE_URL]`
>
> A couple of quick notes so there are no surprises:
> - **Digital PDFs only** right now (scanned/image PDFs are rejected upfront).
> - **Zero retention:** files are processed in memory and not stored.
>
> If anything looks off on your bank's layout, let me know—we're actively polishing formats!

---

## 2. QuickBooks / Xero Facebook Groups — Beta Feedback Post

**When to use:** Asking 3–5 solo bookkeepers to try it on a catch-up cleanup in exchange for honest feedback.

**Post template:**
> Hey everyone — quick question for anyone doing catch-up / historical bookkeeping when a bank only gives PDFs.
>
> We built a tiny web tool (**StatementCheck**) that converts **digital PDF bank statements** into **QuickBooks, Xero, or Standard CSVs**—and automatically checks the running balance on every row so any mismatch is flagged before you import.
>
> - Zero retention (nothing is saved)
> - No expiring monthly credits
>
> Looking for **3–5 bookkeepers** to test it on a real digital statement right now and tell us what breaks or what bank layout we should support next. Drop a comment or DM me and I'll send the link!

---

## 3. Direct DM / LinkedIn Follow-Up (Catch-Up Bookkeepers)

**When to use:** Reaching out to freelance bookkeepers or posting a 30-second screen recording.

**Message template:**
> Hey [Name] — saw you handle QBO/Xero catch-up cleanups. Quick one: when clients hand you digital PDF bank statements, we built a lightweight tool (**StatementCheck**) that parses them, math-checks every running balance (highlighting any mismatch for a 1-click inline fix), and exports a clean QBO/Xero CSV with zero file storage.
>
> You can test it free here: `[YOUR_LIVE_URL]`
>
> Would love to know if it saves you time on your next month-end batch!
