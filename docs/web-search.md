# Web search

## What it is

Web search lets Hearth look things up on the internet and answer from what it finds. The model still runs locally. Only the search query is sent to an outside search service. It is on by default and needs no account or API key.

## How to use it

- Type `/search <query>`, for example `/search who won the 2026 World Cup`. `/web` and `/google` do the same.
- Click **Web search** in the composer. Text you already typed becomes the query.
- Ask normally. The model decides on its own whether to search, and is told to do so for specific factual questions, fact checks, recent or changing facts, unfamiliar topics, and requests like “search online for…”. If it checks your saved memories first and finds nothing, it is pointed to web search. Use `/search` when you want to be sure it searches.

Numbered source links appear under the reply. Hover one to see the page title, or expand **Tools Used** to read the exact excerpts the model received. Later messages in the same thread keep a shortened copy of those excerpts.

Turn the feature off with **Allow web search** in [Settings](settings.md).

### Providers

| Order | Service | Optional key in `.env` |
|-------|---------|------------------------|
| 1 | [Keenable](https://keenable.ai) | `KEENABLE_API_KEY` |
| 2 | [Exa](https://exa.ai) | none |
| 3 | [Parallel](https://parallel.ai) | none |
| 4 | [Tavily](https://tavily.com) | `TAVILY_API_KEY` |

The next service is tried when one fails or finds nothing. If only `TAVILY_API_KEY` is set, Tavily goes first. Free keyless access is rate-limited per IP address; a key gives you your own limit. `/search <url>` reads that single page when Keenable answers.

### Privacy and safety

- With `/search`, only the text after the command leaves your machine.
- When the model searches on its own, it writes the query. It is told to keep profile and memory details out, but a small model can slip. The query is visible under **Tools Used** and in the audit log.
- Web pages can contain hidden instructions. After a search, tools that change your memories, reminders, or logs are paused for the rest of that turn. Ask for that action in your next message.

## Static

- Query length: 1–400 characters
- 3 to 6 results per search, using about 22% of `NUM_CTX` (200–2400 tokens)
- At most 2 searches per turn
- Identical queries are reused for 10 minutes
- 12-second timeout per provider

## Dynamic

- `ENABLE_WEB_SEARCH` and the optional API keys
- Live results from the provider

## What you can do

- Search from any workspace
- Use `/search` with no model running; Hearth then lists the results without a summary

## What you cannot do

- Search without an internet connection (the rest of Hearth keeps working)
- Guarantee that results are accurate; check important facts at the source
- Combine a search and a saved memory or reminder in one message

## Related

- [Slash commands](slash-commands.md)
- [Tools](tools.md)
- [Chat](chat.md)
- [Settings](settings.md)
