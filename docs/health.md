# Health log

## What it is

The health log stores meals, drinks, activity, sleep, metrics, and notes. Totals are summed in Python with Decimal arithmetic. The Health Log view copy says: `Totals are summed in Python. The model never adds these numbers.`

The Health workspace system prompt tells the model to log only through tools and never invent calorie, protein, or duration totals.

## How to use it

Open **Health Log**. The view always shows **today**.

Summary tiles: **Entries**, **Meals**, **kcal**, **Protein g**, **Minutes**, **Drink qty**.

To add a row:

1. Choose **Meal**, **Drink**, **Activity**, **Sleep**, **Metric**, or **Note**
2. Fill **Label** (required)
3. Optionally set **Qty**, **Unit**, **kcal**, **protein g**, **minutes**
4. Click **Log**

**Delete** removes a row. Totals refresh after add or delete.

In the Health workspace, you can also chat: “log lunch, 600 kcal, 30 g protein”. The model should call `add_health_entry` and then quote `get_health_summary`. Other workspaces lack the `health` pack unless you PATCH it on.

### How totals are computed

For the chosen day:

- `kcal`, `protein_g`, and `duration_min` sum every row
- `meals` counts rows with category `meal`
- `drink_qty` sums `qty` on rows with category `drink`
- `entries` counts every row

Values are quantized to two decimal places.

### Days other than today

The UI lists and logs today only. The HTTP API accepts `day=YYYY-MM-DD` on list, create, and summary. Tools `get_health_summary` and `list_health_entries` accept an optional `day`. Tool `add_health_entry` always writes today.

## Static

- Categories: `meal`, `drink`, `activity`, `sleep`, `metric`, `note`
- Label max 120; unit max 24 on the tool
- Decimal quantization to 0.01
- Health workspace packs: `health`, `core_memory`, `scheduler`
- UI has no day picker

## Dynamic

- Today’s rows and summary tiles
- Rows for other days if written through the API or listed by tools

## What you can do

- Log today’s health entries from the form without the model
- Ask the Health workspace model to log and summarize
- Delete a mistaken row
- Read another day’s summary through the API or tools

## What you cannot do

- Pick a past day in the Health Log UI
- Have the model add calories itself; it must quote tool totals
- Log through chat in General or Philosophy unless the `health` pack is attached
- Edit a row in place; delete and log again
- Store a health row with a negative qty, kcal, protein, or duration through the tool (those fields must be ≥ 0)

## Related

- [Tools](tools.md)
- [Workspaces](workspaces.md)
- [HTTP API](api.md)
- [Chat](chat.md)
