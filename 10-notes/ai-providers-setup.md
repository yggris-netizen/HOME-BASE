---
type: tool
description: Справочник переменных окружения и эндпоинтов облачных и локальных провайдеров ИИ
status: verified
author: ai
created: 2026-12-11
updated: 2026-12-11
review: 2026-12-18
sources:
  - "00-context/STACK.md"
---
# Настройка провайдеров ИИ

Ключи хранятся локально в неиндексируемом файле `.env.local` в корне `E:\HOME-BASE`.

## Облачные провайдеры
- OpenRouter — `OPENROUTER_API_KEY`
- Google AI Studio (Gemini) — `GEMINI_API_KEY`
- Groq — `GROQ_API_KEY`
- Mistral AI — `MISTRAL_API_KEY`
- SambaNova — `SAMBANOVA_API_KEY`
- AiHubMix — `AIHUBMIX_API_KEY`

## Локальный движок
- Ollama — `OLLAMA_BASE_URL=http://localhost:11434/v1`

Связано с [[00-context/STACK|STACK]] и [[10-notes/home-base-setup|home-base-setup]].
