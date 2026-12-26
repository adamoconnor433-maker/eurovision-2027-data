# Eurovision 2027 data

`data.json` holds public facts about the Eurovision Song Contest 2027: countries, national finals, dates, songs and market odds, each with its source and how sure it is.

`artists.json` holds a short story of each confirmed artist, with its sources. Claude writes them and nobody checks them first.

It is an unofficial fan project, not connected with the EBU or the contest. Scheduled tasks update it and may get things wrong, so check the source before relying on anything. Odds are market prices, not predictions.

`contests.json` holds the results of contests held since December 2026, what is known about the next ones, and who sings in which semi-final once that is drawn.

`export.py`, `artists.py` and `contests.py` build the files and refuse to write one that looks wrong.
