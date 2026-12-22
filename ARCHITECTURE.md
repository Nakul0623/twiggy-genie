# Twiggy Genie — System Architecture

## 1. Overview

Twiggy Genie is an AI-powered food ordering assistant built around a Python commerce backend and an authenticated Model Context Protocol (MCP) server.

The system separates natural-language understanding from business logic. The AI agent interprets user requests and selects appropriate tools, while the backend independently validates and executes commerce operations.

This separation ensures that important operations, including dietary filtering, cart management, and order placement, are enforced by application code rather than relying solely on AI instructions.

## 2. High-Level Architecture

```mermaid
flowchart TD
    U[User] --> A[Conversational AI Agent]
    A --> I[Intent Understanding - Google Gemini]
    I --> C[MCP Client]
    C -->|Streamable HTTP + Bearer Token| M[Authenticated MCP Server]
    M --> T[MCP Commerce Tools]
    T --> S[Backend Services]
    S --> V[Business Rules and Guardrails]
    V --> D[(SQLite Database)]
    D --> V
    V --> T
    T --> M
    M --> C
    C --> A
    A --> U
```

## 3. System Components

### 3.1 Commerce Backend

**Technology:** Python, FastAPI, SQLAlchemy, SQLite.

Responsibilities:

- User authentication and profile management.
- Restaurant and menu management.
- Cart operations.
- Order preview and placement.
- Order tracking and cancellation.
- Dietary and allergen validation.

The backend is the source of truth for commerce operations.

### 3.2 MCP Server

**Technology:** MCP Python SDK, Streamable HTTP.

The MCP server exposes commerce functionality as tools that the AI agent can invoke.

The server:

- Accepts authenticated requests.
- Extracts the user's bearer token.
- Validates the authenticated identity.
- Executes tools using the appropriate user context.
- Returns structured results to the agent.

Each tool uses a database session to perform its operation.

### 3.3 AI Agent

**Technology:** Python, Google Gemini.

The agent is responsible for:

- Understanding natural-language requests.
- Identifying the requested operation.
- Extracting relevant arguments.
- Maintaining conversational context.
- Requesting clarification when information is missing.
- Calling the appropriate MCP tool.
- Presenting results to the user.

The agent does not independently modify the database.

### 3.4 MCP Client

The MCP client connects the conversational agent to the remote MCP server using Streamable HTTP.

It handles:

- HTTP transport.
- Bearer-token authentication.
- MCP session initialization.
- Tool discovery.
- Tool execution.

### 3.5 Database

**Technology:** SQLite and SQLAlchemy ORM.

The database stores:

- Users and authentication information.
- Restaurants.
- Dishes.
- Shopping carts.
- Cart items.
- Orders.
- Order items.
- Order confirmation records.

## 4. MCP Tool Design

The current MCP server exposes ten commerce tools.

| Tool | Responsibility |
|---|---|
| search_restaurants | Discover suitable restaurants |
| get_menu | Retrieve restaurant menus |
| add_to_cart | Add dishes to the cart |
| set_cart_quantity | Set an item's absolute quantity |
| replace_cart_item | Replace a dish with another dish |
| view_cart | Display cart contents |
| preview_order | Validate and preview checkout |
| place_order | Place a confirmed order |
| track_order | Retrieve order status |
| cancel_order | Cancel an eligible order |

Each tool operates within the authenticated user's context.

## 5. Authentication and User Isolation

The system uses bearer-token authentication.

1. A user obtains an authentication token.
2. The MCP client sends the token in the HTTP Authorization header.
3. The MCP server validates the token.
4. The authenticated user is identified.
5. Commerce operations are executed in that user's context.

User isolation is enforced by the backend, preventing users from accessing other users' carts and orders.

## 6. Safety and Business Guardrails

### Dietary Restrictions

Dietary validation is implemented in backend services.

Supported profiles include:

- Vegetarian.
- Jain.
- Eggetarian.
- Non-vegetarian.

### Allergen Protection

Dish allergens are checked against the authenticated user's allergen profile.

Dishes containing restricted allergens are rejected by the backend.

### Restaurant Availability

The backend checks restaurant availability and applicable location constraints before accepting cart operations.

### Order Confirmation

Order placement follows a preview-and-confirm workflow:

1. Validate the cart.
2. Calculate the total.
3. Generate a confirmation record.
4. Ask the user for explicit confirmation.
5. Validate the confirmation record.
6. Place the order.

Confirmation records are time-limited and protected against replay.

### High-Value Orders

Orders exceeding ₹2,000 require an additional confirmation flag.

### Untrusted Data

Restaurant and dish descriptions are treated as untrusted content.

They are not used as system instructions. The backend also avoids exposing restaurant descriptions in restaurant search tool results.

## 7. Order Lifecycle

The order lifecycle is simulated using elapsed time.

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

Order tracking calculates the current simulated status based on the order creation timestamp.

Cancellation and delivery are treated as terminal states.

## 8. Data Flow: Food Ordering

1. The user requests food using natural language.
2. The AI agent identifies the intent.
3. The agent discovers or selects the appropriate MCP tool.
4. The MCP client sends an authenticated request.
5. The MCP server validates the user.
6. The backend executes the operation and applies business rules.
7. The database is updated when necessary.
8. The result is returned through MCP.
9. The agent presents the result to the user.

## 9. Technical Design Decisions

### Backend-Enforced Guardrails

Business-critical rules are implemented in backend code instead of depending exclusively on AI prompts.

**Reason:** AI-generated arguments must never bypass dietary restrictions, authentication, or checkout validation.

### MCP for Tool Integration

MCP provides a standardized interface between the AI agent and commerce functionality.

**Reason:** It separates agent logic from backend implementation and makes tools independently discoverable.

### SQLite for Development

SQLite is used for local development and simple deployment.

**Reason:** It avoids requiring a separate database server during development.

### Google Gemini for Intent Understanding

Google Gemini is used to interpret natural-language requests.

**Reason:** It provides natural-language understanding while deterministic backend services handle actual commerce operations.

## 10. Current Limitations and Future Improvements

Current implementation is under active development.

Planned improvements include:

- Web-based conversational interface.
- Streaming agent responses.
- Live cart updates.
- Automated evaluation across at least 25 sample intents.
- More comprehensive prompt-injection testing.
- Production deployment.
- Improved delivery ETA using actual user coordinates.
- Persistent conversation and preference management.

## 11. Technology Summary

| Layer | Technology |
|---|---|
| Language | Python |
| API Framework | FastAPI |
| Database | SQLite |
| ORM | SQLAlchemy |
| AI Model | Google Gemini |
| Agent | Python |
| Tool Protocol | MCP |
| Transport | Streamable HTTP |
| Authentication | JWT |
| Data Processing | Pandas |
| Testing | Pytest |

---

**Project:** Twiggy Genie  
**Repository:** https://github.com/Nakul0623/twiggy-genie  
**Author:** Nakul Sharma