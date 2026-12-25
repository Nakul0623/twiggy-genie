# Twiggy Genie 🍽️

**An AI-powered conversational food ordering assistant built with Python, FastAPI, Model Context Protocol (MCP), and Google Gemini.**

Twiggy Genie lets users discover restaurants, explore menus, manage their carts, and place and track food orders through natural-language conversations.

It combines an AI agent with an authenticated MCP server and a commerce backend that enforces ordering rules and safety checks.

**Live application:** https://twiggy-genie-obz2.onrender.com
**API documentation:** https://twiggy-genie-obz2.onrender.com/docs
**GitHub repository:** https://github.com/Nakul0623/twiggy-genie

---

## Key Features

### Conversational Food Ordering
- Natural-language restaurant discovery.
- Restaurant menu browsing.
- Add dishes to the cart and update quantities.
- Replace cart items with eligible alternatives.
- Request less-spicy alternatives.
- View and preview cart contents.
- Place, track, and cancel orders.
- Multi-turn conversations with contextual follow-ups.
- Clarification when a request needs additional information.

### AI Agent
- Google Gemini-powered intent understanding.
- Deterministic handling for supported ordering operations.
- MCP tool selection and execution.
- Context-aware conversation handling.
- Confirmation-aware checkout workflow.

### MCP Integration
- Remote MCP server using Streamable HTTP.
- Bearer-token authentication.
- Authenticated user context for tool execution.
- Ten commerce tools exposed through MCP.

### Safety and Business Rules
- Backend-enforced dietary restrictions and allergen checks.
- Restaurant availability and city validation.
- Cart consistency and restaurant restrictions.
- Order preview and explicit checkout confirmation.
- Additional confirmation for orders exceeding ₹2,000.
- Protection against unauthorized access to other users' carts and orders.
- Restaurant and dish descriptions treated as untrusted input.

---

## Live Demo

Try the deployed application:

**https://twiggy-genie-obz2.onrender.com**

The application provides a web-based conversational interface for interacting with the food-ordering assistant.

The backend API documentation is available at:

https://twiggy-genie-obz2.onrender.com/docs

*Note: The application is hosted on Render's free service, so the first request after inactivity may take some time while the service starts.*

---

## Technology Stack

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| Database | SQLite (local), PostgreSQL (production) |
| ORM | SQLAlchemy |
| AI Model | Google Gemini |
| Agent | Python |
| Tool Integration | Model Context Protocol (MCP) |
| MCP Transport | Streamable HTTP |
| Authentication | JWT Bearer Tokens |
| Frontend | HTML, CSS, JavaScript |
| Testing | Pytest |
| Deployment | Render |

---

## Architecture Overview

```text
              User
               |
               v
       Web Interface / CLI
               |
               v
        Conversational Agent
               |
        Gemini Intent Parser
               |
               v
           MCP Client
               |
       Authenticated MCP
          (HTTP Server)
               |
               v
        Commerce Backend
               |
       Business Rule Checks
               |
               v
          SQLAlchemy
               |
               v
       SQLite / PostgreSQL
```

The AI agent interprets user requests and coordinates operations through authenticated MCP tools. The backend remains responsible for enforcing business rules, authentication, cart validation, and order safety.

See [ARCHITECTURE.md](ARCHITECTURE.md) for detailed design and implementation decisions.

---

## MCP Tools

The MCP server exposes ten commerce tools:

| # | Tool | Purpose |
|---|---|---|
| 1 | `search_restaurants` | Discover restaurants |
| 2 | `get_menu` | Retrieve restaurant menus |
| 3 | `add_to_cart` | Add dishes to the cart |
| 4 | `set_cart_quantity` | Update item quantities |
| 5 | `replace_cart_item` | Replace a cart item |
| 6 | `view_cart` | View cart contents |
| 7 | `preview_order` | Preview an order |
| 8 | `place_order` | Place a confirmed order |
| 9 | `track_order` | Track order status |
| 10 | `cancel_order` | Cancel an eligible order |

---

## Dataset

Twiggy Genie uses the supplied challenge dataset:

- 120 restaurants.
- 3,000 dishes.
- Restaurant and dish information.
- Cuisine and location details.
- Dietary and allergen attributes.

Dataset files are maintained under `dataset/twiggy_genie_v1/`.

---

## Evaluation Results

The latest recorded evaluation contains 40 test cases.

| Metric | Result |
|---|---:|
| Total test cases | 40 |
| Successful first-turn tasks | 40 |
| Task success rate | 100% |
| Recorded guardrail violations | 0 |
| Average MCP tool calls | 0.68 |
| Average latency | 1.814 seconds |
| Gemini model calls | 28 |

Additional evaluation details are available in:

- `evals/reports/evaluation_results.json`
- `evals/reports/evaluation_summary.md`

**Evaluation scope:** These results describe the recorded 40-case evaluation run. Dietary, allergen, and budget guardrail categories were marked `NOT_EXERCISED` in that report; the 100% task success rate should not be interpreted as proof that every safety category was exercised.

---

## Getting Started

### Prerequisites

- Python 3.11 or later.
- A Google Gemini API key.
- Git.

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

Replace the placeholder with your own Gemini API key.

**Never commit `.env` files, API keys, or other credentials to GitHub.**

### 5. Start the backend and web application

From the project root:

```bash
python -m uvicorn backend.app.main:app --reload
```

Open the application:

```text
http://127.0.0.1:8000
```

API documentation:

```text
http://127.0.0.1:8000/docs
```

### 6. Run the CLI agent (optional)

Open a second terminal, activate the virtual environment, and run:

```bash
python -m agent.chat
```

The CLI provides an alternative way to interact with the conversational agent.

---

## Running Tests

Activate the virtual environment and run:

```bash
python -m pytest tests/ -v
```

The repository also includes evaluation scripts and reports under `evals/`.

---

## Project Structure

```text
twiggy-genie/
├── agent/
│   ├── chat.py
│   ├── config.py
│   ├── intent.py
│   ├── mcp_client.py
│   └── web_chat.py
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
├── dataset/
│   └── twiggy_genie_v1/
├── docs/
├── evals/
│   ├── reports/
│   └── run_eval.py
├── tests/
├── web/
│   └── index.html
├── ARCHITECTURE.md
├── import_dataset.py
├── requirements.txt
└── README.md
```

---

## Author

**Nakul Sharma**

- GitHub: https://github.com/Nakul0623
- Project: https://github.com/Nakul0623/twiggy-genie

---

*Built as part of an AI Engineer challenge.*
