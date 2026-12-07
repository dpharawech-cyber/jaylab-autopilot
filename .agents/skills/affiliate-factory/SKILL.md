---
name: affiliate-factory
description: Generate multi-platform Thai content drafts with deterministic affiliate link injection, and publish Shopee affiliate posts + first-comment links to a Facebook Page.
---

# AI Content + Affiliate Factory Skill

Use `factory.py`, `post_shopee.py`, and `fb_poster.py` in this workspace.

## Shopee Datafeed -> Pick Cheapest & Most Popular -> Facebook Page Workflow

1. Stream the Shopee Global Datafeed (without saving 4 GB to disk) and extract top cheap + popular items:
```powershell
python feed_picker.py --max-mb 80 --top 20 --min-price 29 --max-price 499 --min-sold 500 --min-rating 4.8
```
2. Generate a preview draft from pick #N (or a manual Shopee URL):
```powershell
python post_shopee.py --from-pick 10 --worker groq-smart
python post_shopee.py --url "https://s.shopee.co.th/..." --title "ชื่อสินค้า" --price "590 บาท" --link-mode comment
```
3. Show the generated caption, first comment, and product image to the user for confirmation.
4. Only after confirming `SHOPEE_AFFILIATE_ID` is set in `.env` and the user approves, publish to the Facebook Page:
```powershell
python post_shopee.py --publish-draft "output/fb_drafts/<draft>.json"
```

Verify Facebook Page connection without posting:
```powershell
python fb_poster.py verify
```

## Multi-Format Batch Workflow
```powershell
python factory.py list
python factory.py run --product ipad-stylus-study --angles 2 --formats tiktok_script facebook_post
```

## Important Rules
- Never fabricate affiliate URLs; always inject exact links provided by the user or `catalog.json`.
- Never publish to Facebook (`--publish` or `--publish-draft` or `fb_poster.py post`) without showing the draft to the user and getting explicit approval first.
