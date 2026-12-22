# Twiggy Genie 🍽️

**An AI-powered food ordering assistant built using Python, FastAPI, MCP, and Google Gemini.**

Twiggy Genie helps users discover restaurants, explore menus, manage shopping carts, and place food orders using natural language.

The project is being developed as part of an AI Engineer challenge, with a focus on authenticated MCP tool execution, dietary safety, order confirmation, and multi-turn conversational interaction.

## Key Features

### Commerce Backend
- Restaurant and dish discovery.
- Menu browsing and dietary filtering.
- Cart management and quantity updates.
- Replace cart items with suitable alternatives.
- Order preview, placement, tracking, and cancellation.
- Simulated order lifecycle.

### MCP Integration
- Remote MCP server using Streamable HTTP.
- Bearer-token authentication.
- Tools for restaurant search, menus, cart operations, and order management.
- Authenticated user context for tool execution.

### AI Agent
- Natural-language intent understanding using Google Gemini.
- Multi-turn conversation support.
- Visible MCP tool execution.
- Clarification when additional information is required.
- Explicit confirmation before placing an order.

### Safety and Guardrails
- Backend-enforced dietary restrictions.
- Allergen filtering.
- Restaurant availability and location checks.
- Order confirmation before checkout.
- Additional confirmation for orders exceeding ₹2,000.
- Protection against unauthorized access to other users' carts and orders.
- Restaurant and dish descriptions treated as untrusted data.

## Technology Stack

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| Database | SQLite, SQLAlchemy |
| AI Model | Google Gemini |
| Agent | Python |
| Tool Integration | Model Context Protocol (MCP) |
| Authentication | JWT Bearer Tokens |
| Data Processing | Pandas |
| Communication | Streamable HTTP |
| Testing | Pytest |

## Project Structure

```text
twiggy-genie/
│
├── agent/
│   ├── chat.py
│   ├── config.py
│   ├── intent.py
│   └── mcp_client.py
│
├── backend/
│   └── app/
│       ├── main.py
│       ├── database.py
│       ├── mcp_server.py
│       ├── models/
│       ├── routers/
│       ├── schemas/
│       ├── security/
│       └── services/
│
├── dataset/
│   └── twiggy_genie_v1/
│
├── tests/
├── evals/
├── docs/
├── requirements.txt
├── .gitignore
└── README.md
```

## Dataset

The project uses the Twiggy Genie challenge dataset containing:

- 120 restaurants.
- 3,000 dishes.
- 40 sample user intents.
- Restaurant and dish information.
- Dietary preferences and allergen information.

The dataset is available in CSV and JSON formats.

## Getting Started

### 1. Clone the repository

```bash
git clone https://github.com/Nakul0623/twiggy-genie.git
cd twiggy-genie
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

Activate it on Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```bash
python -m pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file in the project root:

```env
GEMINI_API_KEY=your_gemini_api_key
MCP_URL=http://127.0.0.1:8000/mcp/
```

Replace the placeholder with your own Google Gemini API key.

**Never commit your `.env` file or expose API keys publicly.**

### 5. Start the backend

```bash
uvicorn backend.app.main:app --reload
```

Backend API documentation:

```text
http://127.0.0.1:8000/docs
```

### 6. Start the AI agent

Open a second terminal, activate the virtual environment, and run:

```bash
python -m agent.chat
```

The agent connects to the authenticated MCP server and requests an evaluation bearer token when needed.

## MCP Tools

The current MCP server exposes the following tools:

1. `search_restaurants`
2. `get_menu`
3. `add_to_cart`
4. `set_cart_quantity`
5. `replace_cart_item`
6. `view_cart`
7. `preview_order`
8. `place_order`
9. `track_order`
10. `cancel_order`

## Architecture

The application follows a layered architecture:

- **User Interface:** Current conversational CLI.
- **AI Agent:** Understands natural-language requests and selects tools.
- **MCP Client:** Communicates with the remote MCP server.
- **MCP Server:** Exposes authenticated commerce tools.
- **Backend Services:** Enforce business rules and safety checks.
- **Database:** Stores users, restaurants, dishes, carts, and orders.

Detailed architecture and design decisions will be documented in `ARCHITECTURE.md`.

## Development Status

The backend, authenticated MCP integration, and core conversational ordering workflows are implemented and undergoing further development.

The web interface, automated evaluation suite, deployment, and final documentation are still in progress.

## Author

**Nakul Sharma**

GitHub: https://github.com/Nakul0623

Repository: https://github.com/Nakul0623/twiggy-genie

---

*Built as part of an AI Engineer challenge.*