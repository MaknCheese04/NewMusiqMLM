import asyncio, sys
sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")
from weekly import weekly_lists  # noqa: E402

async def main():
    for key, label in [a.split("=", 1) for a in sys.argv[1:]]:
        d = await weekly_lists(key, label, wait=600)
        print(key, len(d["top_songs"]), flush=True)

asyncio.run(main())
