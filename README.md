# YouTube Video Summarizer

Turn captioned YouTube videos into structured summaries with Google Gemini — key moments, quizzes, action items, and more.

Repository: [github.com/yusuferoglu52/youtube_video_summarizer](https://github.com/yusuferoglu52/youtube_video_summarizer)

## Features

- Works with a YouTube URL or video ID; warns when no caption/transcript is available.
- Summaries powered by **Gemini**; sidebar controls for **API key** (session only), **output language** (Turkish / English), length, format, and model selection.
- Long transcripts are chunked and merged into a single summary.
- Summary history and cache files are stored locally (the API key is not written to disk).
🎯 Key moments extraction with timestamps
🧠 AI-powered structured summaries
🌍 Multi-language output (TR/EN)
📊 Adjustable summary length & format

## Requirements

- Python **3.10+** (the Docker image uses **3.12**)
- A **Gemini API** key from [Google AI Studio](https://aistudio.google.com/apikey) or Google Cloud
- The video must have an **available caption / transcript** (auto-generated or user-uploaded)

## Setup

```bash
git clone https://github.com/yusuferoglu52/youtube_video_summarizer.git
cd youtube_video_summarizer
python -m venv .venv
```

Windows (PowerShell):

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

macOS / Linux:

```bash
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

The app opens at `http://localhost:8501` by default.

## API key

- **Local:** Enter your Gemini API key in the sidebar when the app loads. It is kept in session state only and is not committed to the repo.
- **Streamlit Cloud:** See `.streamlit/secrets.toml.example` and set `GOOGLE_API_KEY` in the Cloud secrets UI. Never commit a real `secrets.toml` file to Git.

## Docker

```bash
docker build -t youtube-summarizer .
docker run --rm -p 8501:8501 youtube-summarizer
```

You can enter the key in the Streamlit UI inside the container, or supply it via environment variables / your platform’s secret management.

## Security

Checklist for API keys, `.env`, and `secrets.toml`: [SECURITY.md](SECURITY.md).

## License

This project is licensed under the [MIT License](LICENSE).
