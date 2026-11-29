# South Korea economic monitor — public API edition

No API keys required. Python 3.12 recommended. This is a replacement for the earlier Korean-key edition, not a live hosted dashboard.

## Deploy
1. Extract the ZIP. Upload the **contents** of the folder (including `.github/workflows/refresh.yml`) to a GitHub repository. Remove the old version of `snapshot.json` if replacing a Korean-source deployment.
2. In GitHub Actions select **Refresh official data**, then **Run workflow**. Enable Actions and repository workflow write permissions if needed. The workflow commits `snapshot.json` and runs every six hours (UTC); schedules may be delayed by GitHub.
3. At https://share.streamlit.io/ deploy the repo, main file `app.py`. No secrets are needed. The app reads the committed snapshot; it can also refresh locally when open. Local refreshes in Streamlit Cloud are not committed back to GitHub. The scheduled workflow is the persistent refresh mechanism.
4. Inspect refresh diagnostics and compare observations with official portals before submission. A missing or failed series is not replaced with fabricated data.

Local usage: `pip install -r requirements.txt`, `python test_math.py`, `python refresh.py`, `streamlit run app.py`.

## Sources and transformations
- GDP: OECD QNA real GDP YoY percentage growth, quarterly. https://data-explorer.oecd.org/ (dataset DSD_NAMAIN1@DF_QNA_EXPENDITURE_GROWTH_OECD).
- Trade: UN Comtrade public monthly preview, reporter 410, world partner 0, total merchandise, X/M, USD values divided by 1 billion. https://comtradeplus.un.org/ . Preview restrictions may prevent the full historical batch from loading; diagnostics will show this rather than silently using incomplete history.
- Policy rate: BIS WS_CBPOL D.KR, daily percent. https://data.bis.org/topics/CBPOL
- CPI: OECD national all-items NSA index, monthly; 2018 classification preferred, 1999 dataset alternative; a single complete series is used rather than splicing index levels. Korea inflation = 100*(CPI_t/CPI_t-12 - 1). Euro area uses EA20. https://www.oecd.org/en/data/indicators/inflation-cpi.html
- FX: ECB EXR daily reference rates. KRW/EUR divided by foreign units/EUR on matching dates; EUR direct. Per ONE foreign currency unit, including JPY. https://data.ecb.europa.eu/
- RER: monthly mean of daily cross-rates * foreign CPI / Korean CPI, divided by the average raw RER for Jan 2015–Dec 2019 * 100. Completed months only, inner join, no imputation. Higher index indicates real won depreciation relative to benchmark, not proof of misvaluation. Four bilateral indices, not REER.
- Data from Jan 2014 for growth calculations; default display Jan 2015 onward. Dates are observation periods, timestamps are successful retrieval times in KST. Overall success requires all feeds and derived series to succeed. Failed feeds retain previous successful snapshots and show diagnostics.

## Verification checklist
- Compare latest GDP YoY in OECD with dashboard quarter; verify same measure and seasonal adjustment.
- Compare UN monthly exports and imports, subtract and divide by 1e9; check month and both flows.
- Compare latest BIS D.KR with BOK base rate history.
- Compare Korea CPI and CPI 12 months earlier; calculate YoY independently.
- Compare each FX rate with same-date ECB source; divide KRW/EUR by USD/EUR, JPY/EUR or CNY/EUR.
- Download RER inputs and compute S*foreign CPI/Korea CPI and the 60-month benchmark; confirm index and latest period.
- Run workflow twice and inspect last successful refresh vs latest observation date. Confirm failures don't erase old data.

## Status and limitations
Python syntax and synthetic mathematical tests passed. The execution environment cannot resolve external API hosts, so authenticated-free live endpoints, exact OECD series coverage, BIS CSV format, Comtrade preview batch limits and end-to-end deployment remain untested. International institutions may disseminate Korean agency data with a publication lag. No data snapshots are included. For later switching, all public adapters live in `public_sources.py`; previous Korean adapters are preserved in `korean_sources.py` (not used). Change the import in `refresh.py` after validating those adapters and clear the old snapshot before mixing providers.
