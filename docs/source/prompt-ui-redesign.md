Claude Code Prompt — Fund Manager Platform UI/UX Transformation
Act as a senior fintech product designer, institutional wealth-management software architect and frontend engineer.
I have an existing Fund Manager Portfolio Management Platform. The application already contains:

* Portfolio overview
* Holdings and allocation
* Portfolio simulator
* Rebalancing and profit-booking functionality
* Withdrawal and partial selling
* Investment proposals
* Approval workflows
* Paper trading and order management
* Portfolio rules and backtesting
* Fibonacci levels
* Operations and reconciliation
* Trade ledger
* CSV reporting

Your task is to transform the existing application into a premium, institutional-grade portfolio management platform.
1. Most important instruction
DO NOT rebuild the application from scratch.
First inspect the complete repository, understand its architecture, identify the existing routes, components, database structure, calculations and integrations.
Preserve all existing working functionality.
Do not replace working business logic with mock implementations.
2. Design direction
Create a sophisticated financial technology interface inspired by institutional portfolio management terminals and premium wealth-management platforms.
Visual direction:

* Deep navy and sophisticated neutral backgrounds.
* Clean white and light-grey content surfaces.
* Emerald for positive financial performance.
* Red for negative performance.
* Blue for primary actions and selections.
* Professional typography.
* Consistent spacing and alignment.
* High-quality financial charts.
* Elegant tables with proper financial number formatting.

Avoid:

* Generic SaaS dashboard appearance.
* Excessively rounded cards.
* Unnecessary gradients.
* Tiny typography.
* Overcrowded tables.
* Excessive animations.

The result should look like a commercial financial product that could be demonstrated to professional fund managers.
3. Redesign the application navigation
Organise the existing modules into:

1. Dashboard
2. Portfolios
3. Analytics
4. Recommendations
5. Proposals & Approvals
6. Orders & Trades
7. Risk & Rules
8. Operations
9. Reports

Preserve existing routes and functionality wherever possible.
4. Dashboard improvements
Create an executive-level portfolio dashboard displaying:

* Total AUM
* Invested capital
* Current market value
* Unrealised P&L
* Realised P&L
* Cash balance
* Daily portfolio returns
* Overall portfolio returns

Add:

* Portfolio performance chart.
* Asset allocation chart.
* Sector allocation.
* Top gainers and losers.
* Largest holdings.
* Portfolio concentration.
* Recent transactions.
* Pending proposals and approvals.

Provide useful date filters and portfolio selectors.
5. Holdings and portfolio analytics
Improve the holdings table with:

* Stock symbol
* Quantity
* Average purchase price
* Current market price
* Invested value
* Market value
* Unrealised P&L
* Return percentage
* Portfolio weight
* Target weight
* Allocation deviation

Add sorting, filtering, search and expandable stock details.
6. Recommendation engine
Make recommendations easier to understand.
Each recommendation should explain:

* What action is proposed?
* Why is the action being proposed?
* What is the current portfolio allocation?
* What is the target allocation?
* What quantity is proposed?
* What are the estimated costs?
* What is the expected portfolio impact?
* What are the associated risks?

Maintain the existing approval workflow.
7. Proposal and order management
Make proposals and orders look like professional institutional workflows.
Clearly distinguish:

* Draft
* Submitted for approval
* Approved
* Rejected
* Executed
* Partially filled
* Cancelled

Provide a detailed audit history and maker-checker approval process.
Never allow a paper-trading action to execute a live trade.
8. Operations and reporting
Improve the presentation of:

* Broker synchronisation
* Reconciliation
* Alerts
* Corporate actions
* Trade ledger
* Historical transactions
* Financial reports

Add export options where existing functionality permits.
9. Responsive design
Make the platform usable on:

* Desktop
* Laptop
* Tablet
* Mobile

Desktop should remain the primary design target.
10. Technical safeguards
Before making changes:

1. Inspect package.json and the existing framework.
2. Identify all existing components and routes.
3. Understand the current state-management approach.
4. Identify all API calls and database integrations.
5. Identify paper-trading and live-trading boundaries.
6. Preserve existing financial calculations.

Do not:

* Invent financial data.
* Hardcode production financial values.
* Break existing API integrations.
* Remove existing modules.
* Change FIFO calculations without tests.
* Introduce unverified broker integrations.

Add tests for any financial logic you modify.
11. Execution process
Work in phases:
Phase 1: Audit the existing application and provide an implementation plan.
Phase 2: Establish the design system, typography, colour palette, navigation and reusable components.
Phase 3: Redesign the dashboard and portfolio pages.
Phase 4: Redesign recommendations, proposals, approvals and orders.
Phase 5: Redesign risk, rules, operations and reporting.
Phase 6: Test all existing workflows and financial calculations.
Phase 7: Test responsive layouts and fix visual inconsistencies.
Do not stop after producing a design plan. Implement the changes in the existing repository.
At the end, provide:

* Files modified.
* Features improved.
* Existing functionality preserved.
* Tests performed.
* Outstanding issues.
* Any required environment variables or deployment steps.

The final result should feel like a premium institutional portfolio management product, not a student project or a basic admin dashboard.
