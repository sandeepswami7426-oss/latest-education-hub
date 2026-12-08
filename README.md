# Latest Education Hub

Education news, government jobs, results, current affairs and quizzes.
Live site: https://sandeepswami7426-oss.github.io/latest-education-hub/

## How it works
- `update_site.py` downloads the public Hindustan Times RSS feeds, saves them in `data/news.json`
  and fills the marked `<!--NEWS:...-->` areas of the HTML pages. It also refreshes `sitemap.xml`.
- `.github/workflows/update-news.yml` runs that script every 3 hours (or by hand from the Actions tab).
- Quizzes live in `quizzes.html` (the `QUIZZES` list near the bottom). Add questions there.

## Do not delete
The `<!--NEWS:name:start-->` / `<!--NEWS:name:end-->` comments and `<!--UPDATED:start-->` / `<!--UPDATED:end-->`
comments in the HTML files. The script writes the headlines between them.
