# Finance log

## What it is

The finance log stores income, expenses, savings, and planned amounts. Totals use Decimal arithmetic quantized to two places. The Finance Log view copy says: `Amounts use Decimal arithmetic quantized to 2 places. Default currency is INR.`

The Finance workspace system prompt tells the model to record amounts through tools and quote tool totals exactly.

Net is `income − expense − saving`. Planned amounts are summed and shown; they are not subtracted in net.

## How to use it

Open **Finance Log**.

Period tabs: **Day**, **Month**, **All**. The page’s first load uses the client default period `month`. Click a tab to switch.

Summary tiles: **Income**, **Expense**, **Saving**, **Planned**, **Net**, **Currency**.

To add a row:

1. Choose **Expense**, **Income**, **Saving**, or **Planned**
2. Enter **Amount** (greater than 0)
3. Optionally enter **Category** and **Note**
4. Click **Add**

Empty category displays as `uncategorized`. **Delete** removes a row.

In the Finance workspace, chat can call `add_finance_entry`, `get_finance_summary`, and `list_finance_entries`. The `math` pack is also attached so the model can use `calculate` for side arithmetic.

### Periods

- **day** — today’s date
- **month** — days whose `YYYY-MM` matches the current month
- **all** — every row for the summary; the list endpoint returns at most 200 rows

The UI always writes today’s date. The create API accepts an optional `day`. The tool always writes today.

### Currency

Default currency is `DEFAULT_CURRENCY` (`INR` unless you change `.env` or a SQLite override). The UI form does not send a currency, so new UI rows use the default. The tool and API may pass `currency`. Summary currency is the default, then overwritten by the last row’s currency in the period.

## Static

- Kinds: `income`, `expense`, `saving`, `planned`
- Quantization to 2 decimal places, half-up
- Net formula
- Default currency `INR`
- Finance workspace packs: `finance`, `math`, `core_memory`, `scheduler`
- List cap of 200 on `period=all`

## Dynamic

- Finance rows
- Summary tiles for the selected period
- Currency on each row
- `DEFAULT_CURRENCY` if you change it

## What you can do

- Log amounts from the form without the model
- Switch Day / Month / All
- Ask the Finance workspace model to record and summarize
- Delete a mistaken row
- Use `/calc` or the `calculate` tool for extra arithmetic

## What you cannot do

- Have the model add the ledger itself; it must quote tool totals
- Log through chat in General or Health unless the `finance` pack is attached
- Enter amount `0` or a negative amount
- Pick a past day or a custom currency from the Finance form
- Edit a row in place; delete and add again
- Treat planned amounts as part of net

## Related

- [Tools](tools.md)
- [Workspaces](workspaces.md)
- [Slash commands](slash-commands.md)
- [Configuration](configuration.md)
- [HTTP API](api.md)
