import streamlit as st
from agent.core import run_agent
from config import MODEL_NAME

st.set_page_config(page_title="TaskPilot AI", page_icon="🤖")
st.title("TaskPilot AI")
st.caption("Tool-using LLM agent | Development scaffold")
st.info("Starter interface only. Live LLM execution and approval are pending integration.")
st.caption(f"Configured model: {MODEL_NAME}")
request = st.text_area("What would you like to accomplish?")
if st.button("Run", disabled=not request.strip()):
    result = run_agent(request)
    st.warning(result["message"])
    st.json(result["trace"])
