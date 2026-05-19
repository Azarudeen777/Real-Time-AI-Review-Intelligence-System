@echo off
echo Starting Streamlit Dashboard...
cd /d %~dp0
streamlit run frontend/streamlit_app.py --server.port 8501
