# Rights and data distribution

The repository contains materials with **different rights**. The root [MIT license](LICENSE) applies to original project software in `src/bakken_production/`, tests, and original build/analysis scripts. Copyright © 2026 Badlands Analytics LLC. Third-party dependencies retain their own licenses; they are declared in `pyproject.toml` and their source is not vendored here. The installed direct dependencies' package metadata identifies MIT, Apache 2.0, BSD, or other permissive terms. This review does not certify every transitive dependency or future contribution.

## Technical white paper and written research

The technical white paper, its LaTeX source and bibliography, and research prose in `reports/` are **© 2026 Badlands Analytics LLC. All rights reserved.** Their presence in this repository does not place them under MIT. The [published paper](https://badlandsanalytics.com/assets/badlands_analytics_bakken_forecasting.pdf) can be read and cited; redistribution rights are not granted here.

## Original research figures

Original Badlands Analytics figures in `reports/figures/final_evaluation/` and `reports/whitepaper/figures/` are **© 2026 Badlands Analytics LLC, licensed under [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/)**, except where a figure states otherwise. Please credit Badlands Analytics LLC, identify the figure and source repository or paper, link the license, and note changes. This applies to the original chart design and rendering. It does **not** grant rights over underlying third-party DMR data. The publication audit found no direct source workbook rows, well identifiers, or FileNos embedded in the proposed static figure labels; illustrative forecast figures show derived cumulative forecasts for anonymous examples.

## Branding

The Badlands Analytics name, wordmark, logos, and other brand assets are **all rights reserved**. No trademark or branding license is granted by MIT or CC BY 4.0.

## North Dakota DMR production data

North Dakota DMR production workbooks are third-party material and are **not covered by our licenses**. The [DMR monthly production report index](https://www.dmr.nd.gov/oilgas/mprindex.asp) provides public reports and notes that amended Excel files may differ from PDFs. The [DMR legal disclaimer](https://www.dmr.nd.gov/oilgas/disclaimer.asp) addresses accuracy, timeliness, and reliance, but neither inspected page states an express redistribution license for Excel files or row-level derivatives. Permission to redistribute them remains unresolved; public access does not establish that permission.

This repository therefore excludes raw workbooks, provenance sidecars accompanying them, normalized and gold Parquet, row-level labels and predictions, fitted model binaries, and generated intermediate files. Obtain reports directly from DMR and review applicable terms before using or sharing them. The included aggregate research findings and charts are original analysis; no permission to redistribute the underlying data is asserted.
