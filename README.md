# Vaakku Mazha ☔

Falling-words typing game in Manglish: type each English word before it hits the water.
Solo play runs entirely in the browser (GitHub Pages). The **Online 2 player race** uses
`server.py` (WebSocket rooms on Render, proxied through a Cloudflare Worker):
both players get the same seed, see each other's score and water live, and every
5-word combo sends the opponent 🔥 extra words. First house to flood loses.

- Play: https://sarovarks.github.io/vaakku-mazha/
- Run the server locally: `pip install -r requirements.txt && python server.py` → http://localhost:8765
- Test: `python sim_race.py .`
