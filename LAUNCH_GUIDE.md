# StatementCheck — Mobile-Friendly Launch Checklist (₹0 Setup)

Everything below can be done from your phone browser in ~15 minutes with **₹0 upfront cost**.

---

## Step 1: Create Your 2 Payment Links
Use **Razorpay Payment Links**, **Stripe Payment Links**, or **Gumroad** (whichever is fastest for your account):
1. **100-Page Pack (`$5` / ~₹420)** — one-time payment link. Copy the URL.
2. **Monthly Pro (`$19/mo` / ~₹1,600/mo)** — recurring or monthly payment link. Copy the URL.

*(Keep both URLs in your phone's notes—you'll paste them in Step 3.)*

---

## Step 2: Deploy Free on Render
1. Put `projects/statement-check/` in a GitHub repository (if it's not pushed yet, approve the push when we ask or upload via GitHub mobile/web).
2. Log in to **Render** (`render.com`) on your phone → **New +** → **Blueprint** (or **Web Service**) and connect that repo.
3. Render reads [render.yaml](file:///data/user/0/ai.antigem/files/home/projects/statement-check/render.yaml) automatically:
   - **Plan:** `free`
   - **Build:** `pip install -r requirements.txt`
   - **Start:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - **Health Check:** `/health`

---

## Step 3: Plug In Your Payment Links
In Render → your `statement-check` service → **Environment**:
1. Add `PACK_CHECKOUT_URL` = *(your 100-Page Pack link)*
2. Add `PRO_CHECKOUT_URL` = *(your Monthly Pro link)*
3. Save & let Render redeploy (takes ~1–2 minutes).

---

## Step 4: 60-Second Live Smoke Test
Once Render shows **Live**, open your URL in your phone browser:
1. Visit `https://your-app.onrender.com/health` → should show `ok`.
2. Open the main page → confirm both pricing buttons open your payment links (no `(Link Pending)` label).
3. Upload one digital PDF bank statement → check the math table → tap **Download CSV**.

---

## Step 5: Get Your First Users (Day 1)
Open [OUTREACH_TEMPLATES.md](file:///data/user/0/ai.antigem/files/home/projects/statement-check/OUTREACH_TEMPLATES.md) and start with:
- **Reddit** (`r/Bookkeeping`, `r/Accounting`): reply helpfully to people stuck with PDF-only bank months.
- **QuickBooks / Xero Facebook groups**: offer 3–5 bookkeepers a free test in exchange for feedback.
