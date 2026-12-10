# Montgomery County Crime Insights

An interactive web dashboard for exploring aggregated, published crime records from Montgomery County, Maryland. The project pairs a production-style web application with a reproducible Python forecast workflow.

## Web application

The primary experience is a responsive Next.js website. It offers date, police-district, and offence filters; a monthly trend; broad crime-group composition; district and offence-category comparisons; and plain-language notes about how to interpret the published records.

The site also displays a 12-month countywide forecast of monthly offence-record counts. The forecast is trained from the county's monthly grouped data, compared with a seasonal-naive benchmark using five rolling validation folds, and includes an illustrative range derived from historical validation errors.

### Technology

- **Next.js App Router** and **React** for server-rendered routing and the web application.
- **TypeScript** for typed API responses, filters, and chart data.
- **Recharts** for accessible, responsive visualisations.
- **Socrata Open Data API** for source-side grouped queries. Raw incident rows are not sent to the browser.
- **Next.js route handler caching** and shared HTTP caching for repeated dashboard requests.
- **ESLint** for code-quality checks.

### Run locally

Requirements: Node.js 20.9 or later and npm.

```bash
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000). The website works without an app token for light use. For a public deployment, copy `.env.example` to `.env.local` and add a Socrata app token:

```dotenv
SOCRATA_APP_TOKEN=your-token
```

Keep `.env.local` private. The repository ignores local environment files.

### Production build

```bash
npm run build
npm start
```

The project can be deployed to Vercel or another Node.js host that supports Next.js. Configure `SOCRATA_APP_TOKEN` as a deployment environment variable when needed.

## Train the forecast

The checked-in source snapshot contains monthly aggregate totals by broad crime group. It is small, contains no incident-level rows, and makes the training run reproducible without an API call.

```bash
python -m pip install -r requirements.txt
python model/train_forecast.py
```

To refresh the grouped monthly source data before training, set `SOCRATA_APP_TOKEN` if available and run:

```bash
python model/train_forecast.py --refresh
```

The script excludes the incomplete current month, backtests a random-forest model against a seasonal-naive baseline, selects the lower-error approach, and writes `public/model/forecast.json`. The website reads that artifact directly. Train again whenever the data snapshot or model code changes.

### Current training run

- Training window: July 2016–November 2026 (125 complete months).
- Validation: five rolling folds, 12 months per fold.
- Random forest WAPE: 8.9% (MAE 355.4 records/month).
- Seasonal-naive WAPE: 9.5% (MAE 380.7 records/month).
- Selected model: random forest; 6.6% lower WAPE than the benchmark in these historical holdouts.
- Random-forest mean bias: 143 records/month of overprediction in those holdouts.
- Forecast horizon: December 2026–November 2027.

These are retrospective validation results on one published county dataset. They do not establish causation or predict individual behaviour. The residual band is illustrative and is not a formal confidence interval. This analysis is for descriptive exploration and should not be used to target individuals or direct enforcement.

## Data source and interpretation

**Dataset:** [Montgomery County Crime — dataMontgomery](https://data.montgomerycountymd.gov/d/icn6-v9z3)  
**Dataset ID:** `icn6-v9z3`  
**API:** `https://data.montgomerycountymd.gov/resource/icn6-v9z3.json`

The county's dataset describes founded crime records from 1 July 2016 onward. The catalogue lists daily updates, while the descriptive notes discuss quarterly case-status updates. This is a published open-data feed, not a real-time police dispatch service.

- Counts represent **offence records**, not unique incidents. One incident may contain multiple offence records.
- District totals are not population-adjusted crime rates and do not measure individual risk.
- Records may be preliminary or revised as investigations progress.
- The dashboard does not expose case numbers, exact addresses, or individual coordinate points.
- Aggregations are requested from Socrata so row-level records do not need to be downloaded for the charts.

## Original Python work

- `app.py` is the original Streamlit dashboard. Run it with `streamlit run app.py` after installing the dependencies in `requirements.txt`.
- `Data_Cleaning_CS1_Group.ipynb` is a local coursework artifact and is not included in this public repository because its saved outputs contain row-level identifiers. Some notebook cells also expect a local copy of `dataset_coursework1.csv`, which is not included.

For the notebook, download the relevant CSV from the official data portal and keep it in a local `data/` folder. Do not commit the source CSV or credentials.

## Project structure

```text
├── src/app/                 # Next.js pages, styling, and API route
├── src/components/          # Interactive dashboard and chart components
├── src/lib/                 # Shared TypeScript data types
├── model/                   # Reproducible training and backtest script
├── data/                    # Aggregated monthly source snapshots only
├── public/model/            # Forecast artifact consumed by the website
├── app.py                   # Original Streamlit dashboard
├── package.json
└── requirements.txt
```

## Portfolio summary

Built a responsive crime-data dashboard with Next.js, React, TypeScript, Recharts, and a public Socrata API. Implemented server-side aggregation, cached API requests, interactive filters, responsive visualisations, and a backtested countywide forecast with transparent limits. The original coursework notebook remains a local artifact and is not published in this repository.

