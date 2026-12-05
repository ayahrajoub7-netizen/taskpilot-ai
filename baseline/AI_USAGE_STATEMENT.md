# AI Usage Statement

**Project:** TaskPilot AI: Intelligent Task Management and Workflow Automation Agent
**Role:** Literature Engineer and Baseline Manager
**Name:** Matin Jebraeili
**Date:** 4 December 2026

## AI tool used
Claude (Anthropic), used through the Claude app with web search, a code sandbox and file creation.

## What the AI was used for

| Part of my work | How AI was used | What I did |
|---|---|---|
| **Literature search** | Searched Google Scholar / arXiv for peer-reviewed papers on LLM agents, tool use and chatbot evaluation, and checked that each paper is on arXiv and published at a peer-reviewed venue. | Set the topic and selection criteria (5 certified articles from Google Scholar/arXiv); approved the final five papers. |
| **Literature review report** | Drafted the review of the five papers, the requirement mapping table, the comparison of approaches (quality, speed, cost, privacy, complexity) and the baseline evaluation sections; built the PDF. | Gave the project requirements and team-leader feedback; reviewed the content; requested corrections. |
| **Baseline program** (`gemini_baseline.py`) | Wrote the Python program that sends the test-set prompts to Gemini and records answers, response times, token counts and estimated cost; added rate-limit handling and the resume option. | Specified what the baseline must do; provided the group test set and the project's `LLM_API_KEY` convention; tested and reviewed the code. |
| **Running the tests** | Ran the 18-prompt test set on Gemini 3.5 Flash-Lite and Gemini 3.5 Flash with my own API key and produced the results files. | Created the API key in my own Google AI Studio account, chose the models (per team-leader feedback), and checked the results. |
| **Supporting documents** | Drafted `TEST_CONDITIONS.md` (shared test conditions for the agent and baseline), the README and this statement. | Reviewed them and coordinated the conditions with the evaluation team. |

## Verification
- All five papers were checked against their arXiv pages and venues; citations follow APA style with arXiv IDs.
- Prices and free-tier rules were taken from Google's Gemini API pricing page and, for Flash-Lite, a pricing tracker citing Google's official rates (accessed 4 Dec 2026).
- The baseline's answers in the results files are Gemini's real outputs, recorded unedited. Scoring (Pass/Fail) is done by the team, not by AI.
- The code was tested before use, including with a simulated API to check error handling.

## Data and security
- The API key was used only to run the tests. It is not stored in any project file or in the repository.
- No personal or confidential data was sent to either AI system; the test prompts are fictional tasks.

## Responsibility
I reviewed all AI-assisted work and take responsibility for the submitted content. The AI assisted with search, drafting, coding and running the tests; decisions on scope, models, papers and final content were mine and the team's.
