# Twiggy Genie — System Architecture

## 1. Overview

Twiggy Genie is an AI-powered conversational food-ordering application built with Python, FastAPI, Google Gemini, and the Model Context Protocol (MCP).

Users can discover restaurants, explore menus, manage shopping carts, replace dishes, preview orders, and place, track, or cancel orders through a conversational web interface or CLI.

The architecture separates natural-language understanding from commerce execution. The AI agent interprets user requests and coordinates operations through MCP tools, while the backend independently authenticates users and enforces business rules.

The backend is the source of truth for all commerce operations.

## 2. High-Level Architecture

```mermaid
flowchart TD
    U[User] --> UI[Web Interface]
    U --> CLI[CLI Interface]

    UI --> WA[Web Conversational Agent]
    CLI --> CA[CLI Conversational Agent]

    WA --> AI[Gemini Intent Understanding]
    CA --> AI

    AI --> MC[MCP Client]
    MC -->|Streamable HTTP + Bearer Token| MS[Authenticated MCP Server]

    MS --> MT[MCP Commerce Tools]
    MT --> API[FastAPI Commerce Backend]

    API --> AUTH[Authentication and User Context]
    AUTH --> BR[Business Rules and Guardrails]
    BR --> ORM[SQLAlchemy ORM]

    ORM --> DB[(Database)]

    DB --> ORM
    ORM --> BR
    BR --> MT
    MT --> MS
    MS --> MC
    MC --> AI
    AI --> UI
    AI --> CLI
```

## 3. System Components

### 3.1 Web Interface

**Technology:** HTML, CSS, JavaScript.

The web interface provides the primary browser-based experience.

Responsibilities:

- User interaction and authentication.
- Restaurant discovery and menu exploration.
- Conversational food ordering.
- Cart visibility and management.
- Order-related interactions.
- Displaying agent responses and operation results.

The application is served by FastAPI from `web/index.html`.

### 3.2 Conversational Agent

**Technology:** Python, Google Gemini.

The project supports web-based and CLI conversational interfaces.

The agent is responsible for:

- Understanding natural-language requests.
- Identifying the intended commerce operation.
- Extracting relevant arguments.
- Maintaining conversational context.
- Requesting clarification when necessary.
- Selecting and executing MCP tools.
- Handling multi-turn interactions and pending confirmations.
- Presenting operation results to the user.

Gemini is used for intent understanding. Supported deterministic operations are handled by application logic where appropriate.

The agent does not independently modify the commerce database.

### 3.3 MCP Client

The MCP client connects the agent to the MCP server through Streamable HTTP.

Responsibilities include:

- Establishing MCP sessions.
- Discovering available tools.
- Sending tool requests.
- Passing bearer-token authentication.
- Receiving and processing tool results.

### 3.4 MCP Server

**Technology:** Python MCP SDK, Streamable HTTP.

The MCP server exposes commerce operations as authenticated tools.

Responsibilities:

- Accepting MCP requests.
- Validating authenticated user context.
- Executing commerce tools.
- Coordinating backend operations.
- Returning structured results.

The MCP endpoint is mounted at `/mcp`.

### 3.5 Commerce Backend

**Technology:** Python, FastAPI, SQLAlchemy.

The backend implements the application's commerce functionality.

Responsibilities:

- User authentication and account management.
- Restaurant and menu discovery.
- Cart management and validation.
- Dish replacement.
- Order preview and placement.
- Order tracking and cancellation.
- Dietary and allergen restrictions.
- Business-rule enforcement.

The backend remains responsible for validating every commerce operation, regardless of the agent's interpretation.

### 3.6 Database

**Technology:** SQLAlchemy ORM, SQLite, PostgreSQL.

Database configuration is controlled through `DATABASE_URL`.

- Local development uses SQLite by default.
- Production uses PostgreSQL.

The database stores application entities such as:

- Users and authentication information.
- Restaurants and dishes.
- Shopping carts and cart items.
- Orders and order items.
- Order confirmation information.

## 4. MCP Tool Design

The MCP server exposes ten commerce tools.

| Tool | Responsibility |
|---|---|
| `search_restaurants` | Discover restaurants |
| `get_menu` | Retrieve restaurant menus |
| `add_to_cart` | Add dishes to the cart |
| `set_cart_quantity` | Set an item's quantity |
| `replace_cart_item` | Replace a dish with an eligible alternative |
| `view_cart` | Retrieve cart contents |
| `preview_order` | Validate and preview checkout |
| `place_order` | Place a confirmed order |
| `track_order` | Retrieve order status |
| `cancel_order` | Cancel an eligible order |

Each operation executes in the authenticated user's context.

The backend validates tool arguments and applies the relevant business rules before modifying commerce data.

## 5. Authentication and User Isolation

The application uses JWT bearer-token authentication.

The general authentication flow is:

1. The user authenticates with the application.
2. The application issues an authentication token.
3. The MCP client includes the bearer token in authenticated requests.
4. The MCP server validates the token and identifies the user.
5. Commerce operations execute using the authenticated user's context.
6. The backend restricts access to that user's permitted resources.

User isolation is enforced by backend authorization and ownership checks, preventing unauthorized access to other users' carts and orders.

## 6. Safety and Business Guardrails

Business-critical restrictions are implemented in backend application logic rather than relying exclusively on AI prompts.

### 6.1 Dietary Restrictions

The backend validates dishes against applicable dietary preferences, including supported profiles such as:

- Vegetarian.
- Jain.
- Eggetarian.
- Non-vegetarian.

### 6.2 Allergen Protection

Dish allergen information is checked against the user's restrictions.

The backend rejects cart operations that violate applicable allergen restrictions.

### 6.3 Restaurant and Cart Validation

The backend validates relevant ordering constraints, including:

- Restaurant availability.
- City and location compatibility.
- Restaurant consistency within a cart.
- Dish eligibility.
- Duplicate or invalid cart operations.

### 6.4 Dish Replacement

The `replace_cart_item` operation validates the original cart item and replacement dish.

Replacement rules include:

- The replacement must be available from the appropriate restaurant menu.
- The replacement must satisfy applicable dietary and allergen restrictions.
- The replacement must satisfy the requested spice-level constraint when one is specified.
- The original item's quantity is preserved.
- Cart totals are recalculated.

### 6.5 Order Confirmation

Order placement follows a preview-and-confirm workflow:

1. Validate the cart.
2. Calculate the order total.
3. Generate a time-limited confirmation.
4. Request explicit user confirmation.
5. Validate the confirmation.
6. Place the order.

Confirmation records are time-limited and protected against replay.

### 6.6 High-Value Orders

Orders exceeding INR 2,000 require an additional confirmation step.

This provides an additional safeguard before high-value checkout operations.

### 6.7 Untrusted Data and Prompt Injection

Restaurant and dish descriptions are treated as untrusted data.

They must not override system instructions or backend business rules.

The backend controls tool execution and validates operations independently of descriptive content.

## 7. Order Lifecycle

Order progression is simulated using elapsed time.

```mermaid
stateDiagram-v2
    [*] --> PLACED
    PLACED --> ACCEPTED
    ACCEPTED --> PREPARING
    PREPARING --> OUT_FOR_DELIVERY
    OUT_FOR_DELIVERY --> DELIVERED

    PLACED --> CANCELLED
    ACCEPTED --> CANCELLED
    PREPARING --> CANCELLED
```

Order tracking calculates the simulated status using the order creation timestamp.

Cancellation eligibility is determined by backend rules. Delivered and cancelled orders are terminal states.

## 8. Data Flow: Conversational Food Ordering

1. The user submits a request through the web interface or CLI.
2. The conversational agent processes the request.
3. Intent understanding identifies the requested operation and relevant arguments.
4. The agent selects the appropriate MCP tool.
5. The MCP client sends an authenticated request.
6. The MCP server validates the authenticated user context.
7. The backend executes the requested operation.
8. Backend business rules and guardrails are applied.
9. Database changes are made when required.
10. The result is returned through MCP.
11. The agent presents the result to the user.

For operations requiring confirmation, the agent manages the confirmation interaction before proceeding with the relevant checkout action.

## 9. Dataset and Evaluation

### Dataset

The project uses the supplied Twiggy Genie dataset, containing:

- 120 restaurants.
- 3,000 dishes.
- Restaurant, cuisine, and location information.
- Dietary and allergen attributes.

Dataset files are maintained under `dataset/twiggy_genie_v1/`.

### Evaluation

The recorded evaluation report contains 40 test cases.

| Metric | Result |
|---|---:|
| Total test cases | 40 |
| Successful first-turn tasks | 40 |
| Task success rate | 100% |
| Recorded guardrail violations | 0 |
| Average MCP tool calls | 0.68 |
| Average latency | 1.814 seconds |
| Gemini model calls | 28 |

The evaluation report also records whether specific safety categories were exercised.

Dietary, allergen, and budget guardrail categories were marked `NOT_EXERCISED` in this particular 40-case evaluation. Therefore, the 100% task success rate should not be interpreted as evidence that every guardrail category was exercised.

Evaluation artifacts are available under `evals/reports/`.

## 10. Deployment Architecture

The application is deployed on Render.

**Production components:**

- FastAPI application hosted on Render.
- PostgreSQL database hosted on Render.
- MCP Streamable HTTP endpoint.
- Browser-based web interface served by FastAPI.
- Google Gemini for natural-language intent understanding.

The production database connection is configured through the `DATABASE_URL` environment variable.

The MCP client connects to the deployed MCP endpoint using the configured `MCP_URL`.

Sensitive credentials, including Gemini API keys and authentication secrets, are supplied through environment variables and must not be committed to the repository.

## 11. Technical Design Decisions

### Backend-Enforced Business Rules

Business-critical rules are implemented in backend code.

**Reason:** AI-generated arguments must not bypass authentication, dietary restrictions, cart validation, or checkout confirmation.

### Model Context Protocol

MCP provides a standardized interface between the agent and commerce functionality.

**Reason:** Agent logic remains separate from backend implementation, and tools can be discovered and executed through a consistent protocol.

### SQLite and PostgreSQL

SQLite supports local development, while PostgreSQL is used in production.

**Reason:** This provides a lightweight local setup and a dedicated relational database for the deployed application.

### Google Gemini

Gemini supports natural-language intent understanding.

**Reason:** It enables conversational interaction while deterministic application logic and backend services handle validated commerce operations.

### Confirmation-Based Checkout

Order placement requires an explicit confirmation workflow.

**Reason:** It reduces accidental purchases and provides an additional validation boundary for high-value orders.

## 12. Current Limitations and Future Improvements

Potential areas for further development include:

- More extensive automated safety and adversarial testing.
- Persistent conversational preferences.
- More comprehensive evaluation coverage across edge cases.
- Improved delivery estimates using real delivery and location data.
- Integration with real restaurant ordering and payment providers.
- Production monitoring and observability.
- Additional accessibility and frontend improvements.

---

**Project:** Twiggy Genie
**Repository:** https://github.com/Nakul0623/twiggy-genie
**Live application:** https://twiggy-genie-obz2.onrender.com
**Author:** Nakul Sharma
