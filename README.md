# Streamlit Minimal Dashboard

## Windows PowerShell

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python scripts/update.py
streamlit run app.py
```

`scripts/update.py` will load demo data and fetch World Bank indicators for China.
