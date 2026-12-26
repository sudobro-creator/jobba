# Jobba

A job-finding agent with a website. `public/` is the site; `api/search.py` is the agent, which runs on Vercel.

## Put it online

1. Create a free account at https://vercel.com
2. Install Node.js from https://nodejs.org
3. Open a terminal in this folder and run:

       npx vercel --prod

   Sign in when asked and accept the suggested answers. Use `jobba` as the project name
   (or something like `jobba-ng` if it's taken). Vercel prints your web address at the end.

## Settings

Add these in Vercel under your project > Settings > Environment Variables, then run `npx vercel --prod` again.

| Name | Needed? | What it does |
|---|---|---|
| `JSEARCH_API_KEY` | Recommended | Adds LinkedIn, Indeed, Glassdoor and others. Get it at https://openwebninja.com/api/jsearch |
| `DEFAULT_COUNTRY` | Optional | Two-letter country those listings use when a visitor gives no location. Default: `ng` |

Never put your key in the files themselves.

## Try it on your computer

    python dev.py

Then open http://localhost:3000. To test with your key, copy `.env.example` to `.env` and fill it in.

## Good to know

- Results are reused for 1 hour (6 hours for JSearch), so repeat searches are fast and save your allowance.
- "Search again every hour" works while the page is open in a browser.
- Keep the source names, links and footer credits: Himalayas and Jobicy require them.
- If a source says "couldn't be reached", look in Vercel under your project > Logs.
