# Market data requirements and verified source status

Audit date December 6, 2026. Only publisher documentation was accessed in this pass.

| Source | Coverage and timing | Use and current ruling |
| --- | --- | --- |
| CollegeBasketballData | The documented historical lines endpoint returns games with provider fields such as spread and opening spread. Its schema exposes game start time and no timestamp for the spread. The supplier documents variable coverage including empty lines lists. | Its API terms allow private storage and analysis and publication of derived results, and restrict redistribution of records. The approved local 3,000-row capture is capped and contains no closing prices. A provider spread field of unknown timing cannot qualify as a verified closing line. [Lines](https://api.collegebasketballdata.com/api/lines) · [Availability](https://api.collegebasketballdata.com/data-availability) · [Terms, sections 4–7](https://collegebasketballdata.com/terms) |
| The Odds API | Documents NCAAB featured markets including spreads and timestamped snapshots since November 2020, with five-minute intervals since September 2022. This supports the last eligible observed snapshot under a declared sampling rule. It cannot by itself establish the last tradeable price or complete schedule coverage. | Its terms permit storage, analytical use and derived outputs, and prohibit standalone data redistribution. Historical access requires a paid plan, outside this run's authorization. [Coverage and cadence](https://the-odds-api.com/historical-odds-data/) · [NCAAB market schema](https://the-odds-api.com/sports/ncaab-odds.html) · [Terms](https://the-odds-api.com/terms-and-conditions.html) |
| hoopR | Documents historical schedules, box scores and play-by-play. The public catalog does not provide the required odds timestamps. | An MIT code license does not by itself license the distributed upstream data. No use of these datasets was approved for this run. [hoopR](https://hoopr.sportsdataverse.org/) · [Data catalog](https://github.com/sportsdataverse/hoopR-mbb-data) |

## Acceptance before using a new feed

- Record the provider, terms reviewed, local artifact hashes, requested seasons, filters, source versions, retrieval cutoff, and season completeness checks. Use independent D-I schedule counts to establish coverage. Keep raw rows local and excluded from version control.
- Join canonical game and team IDs, UTC scheduled and actual tip where verified, home/away order, neutral-site status and score orientation. Quarantine collisions and unresolvable differences. Validate opening versus closing semantics and pick one bookmaker or a predeclared consensus.
- For the comparison, define the close as a specifically labeled time-qualified observation strictly before verified tip, with an explicit lag cutoff and a push rule. A scheduled-only time requires a labeled confidence scope. Report how many games lacked each field and whether missingness tracks venue, conference, or season.
- Require independently versioned finals and box-score availability timestamps before using updates as model features. Compare every model on the identical evaluation set. Require moneyline observations and a defined de-vig rule before deriving market win probabilities.

A full season with approved, timestamped odds and verified matching coverage remains unavailable. No market MAE, ATS, or market-calibration result has been measured.
