// Minimal Aentazo webhook receiver for any Node site (Express). `npm i express`
// Aentazo → Connections → Webhook: URL https://yoursite.com/aentazo-webhook, secret = AENTAZO_WEBHOOK_SECRET
const crypto = require("node:crypto");
const express = require("express");

const app = express();
const SECRET = process.env.AENTAZO_WEBHOOK_SECRET;

// Keep the raw body: the signature is computed over the exact bytes Aentazo sent.
app.post("/aentazo-webhook", express.raw({ type: "application/json" }), (req, res) => {
  const expected = "sha256=" + crypto.createHmac("sha256", SECRET).update(req.body).digest("hex");
  const given = req.get("x-aentazo-signature") || "";
  if (given.length !== expected.length || !crypto.timingSafeEqual(Buffer.from(given), Buffer.from(expected))) {
    return res.status(401).json({ error: "invalid signature" });
  }
  const { event, content } = JSON.parse(req.body.toString("utf8"));
  if (event === "content.published") {
    // Save it in your own database / CMS, or just clear your cache.
    console.log("New post from Aentazo:", content.slug, content.title);
  }
  res.json({ ok: true });
});

app.listen(process.env.PORT || 4000);
