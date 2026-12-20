# forgehacks-app

ForgeHacks project. Problem, track and description to come.

## Run it

1. Install Node.js 22 or newer.
2. Copy `.env.example` to `.env` and paste your Gemini API key (free at https://aistudio.google.com).
3. Run `npm start` and open http://localhost:3000.

## How it works

`public/index.html` is the page. It sends questions to `server.js`, which calls Google Gemini with the key from `.env`, so the key never reaches the browser.
