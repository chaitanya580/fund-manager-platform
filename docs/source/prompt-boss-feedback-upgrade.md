CLAUDE CODE – FUND MANAGER PLATFORM: BOSS FEEDBACK & PRODUCT UPGRADE
You are working on an existing Fund Manager Platform developed for IWS Finserv. I have already built and demonstrated the application to my boss.
Your task is NOT to create a new application. Your task is to inspect the existing codebase, understand its functionality, and upgrade it according to the requirements below.
1. Product vision
This platform will be an institutional-grade investment research, portfolio analytics and portfolio management system for IWS Finserv's planned fund.
It must combine:

* EcoData financial datasets.
* Fundamental analysis.
* Technical analysis.
* Behavioural analytics.
* AI-powered company research.
* Portfolio management.
* Brokerage integration and trade execution.

2. Requirements discussed with management
A. Portfolio management

* Portfolio upload and management.
* Holdings, quantity, average cost, current price and unrealised P&L.
* Portfolio weightage and allocation.
* Target allocation versus current allocation.
* Automatic calculation of allocation differences.
* Identify overweight and underweight stocks.
* Profit-booking and rebalancing tools.
* Buy/sell percentages for individual holdings and multiple holdings.
* Portfolio allocation should update following confirmed trades.

Example: If a stock's original allocation was 3% and its current allocation becomes 5%, highlight the 2-percentage-point difference and allow the manager to evaluate profit booking.
B. Zerodha integration

* Investigate Zerodha Kite Connect API.
* Account connection and authentication.
* Fetch holdings, positions and orders.
* Display live or appropriately timestamped market information.
* Prepare buy/sell orders.
* Require authorised user confirmation before executing trades.
* Maintain order history, execution status and audit logs.

Do not simulate a successful live trade or claim a real brokerage connection without actual integration.
C. Behavioural analytics – FIRST ANALYTICS PRIORITY
This was explicitly prioritised by management.
Build analytical capabilities to understand:

* Trading volume changes.
* Investor reactions to companies.
* Market sentiment.
* Dividend announcements and market reactions.
* News-driven price movements.
* Changes in investor behaviour.
* Market expectations versus actual outcomes.

Create a meaningful behavioural analytics dashboard with charts, company comparisons and explainable insights.
D. Conference-call intelligence
For every company in the selected portfolio:

* Collect quarterly earnings-call transcripts.
* Support video/audio transcript analysis where permitted.
* Summarise management commentary.
* Extract forward-looking statements.
* Record company promises and targets.
* Compare previous promises with actual results.
* Track execution progress over time.
* Flag missed commitments and potential inconsistencies.

Example: A company promises to double its manufacturing capacity within two years. The system should track that commitment and evaluate whether it was achieved.
E. News intelligence

* Analyse relevant company news.
* Track historical and recent news.
* Compare news with stock movements.
* Identify market expectations.
* Evaluate actual results against expectations.
* Generate company-specific research reports.

F. Company business-model analysis
Provide deeper company comparisons.
Examples discussed:

* IIFL Finance versus Muthoot Finance.
* UTI AMC versus other asset management companies.

Analyse revenue sources, business models, sector exposure, diversification, risks and competitive advantages.
G. Fundamental and technical analysis
Expand beyond basic financial data:

* Financial statements.
* Valuation metrics.
* Historical returns.
* Stock volume.
* Price movements.
* Technical indicators.
* Sector comparisons.
* Company-specific valuation insights.

H. Tax and profit-booking

* Estimate short-term and long-term capital gains.
* Calculate potential tax impact before selling.
* Display realised and unrealised gains.
* Provide tax-aware profit-booking scenarios.

All tax calculations must use configurable, verified rules rather than hardcoded assumptions.
3. EcoData integration
EcoData is the underlying financial data platform.
Use existing EcoData infrastructure as the primary data source wherever possible.
The Fund Manager Platform should:

* Reuse existing financial datasets.
* Access relevant Indian and US market information.
* Avoid duplicating data storage unnecessarily.
* Build additional analytical layers on top of EcoData.
* Support company-level and portfolio-level research.

Management also discussed keeping this product within the EcoData ecosystem, potentially as a separate Fund Manager module under the existing branding.
4. Existing application – mandatory inspection
Before changing anything:

1. Inspect the complete codebase.
2. Understand existing dashboard, simulator, proposals, orders, rules and reporting modules.
3. Identify existing calculations and business logic.
4. Check existing API integrations and database structures.
5. Identify mocked, simulated and incomplete functionality.

The existing application already has portfolio overview, performance, holdings, gains/losses, transactions, simulators, profit-booking workflows, order management, rules and reporting.
Preserve working features. Do not unnecessarily replace existing implementations.
5. Development instructions
Work in this sequence:
Phase 1: Codebase audit and management-feedback gap analysis.
Phase 2: Improve portfolio allocation and profit-booking analytics.
Phase 3: Build behavioural analytics.
Phase 4: Build conference-call and management-commitment intelligence.
Phase 5: Improve company research, news and valuation analytics.
Phase 6: Implement EcoData integration.
Phase 7: Implement and validate brokerage integration.
Phase 8: Testing, security, reporting and production readiness.
6. Expected output
First provide:

* Existing feature inventory.
* Missing functionality.
* Priority matrix.
* Technical implementation plan.
* Database and API changes required.

Then implement improvements incrementally.
Do not destroy existing features, redesign everything unnecessarily, introduce fake financial data as real data, or mark incomplete integrations as completed.
The final product should look and function like a serious institutional investment management platform suitable for IWS Finserv's planned fund launch in January–February 2027.
