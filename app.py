import streamlit as st
from PIL import Image
from detector import check

st.title("Bank login page checker")
file = st.file_uploader("Screenshot of the login page", type=["png", "jpg", "jpeg"])
url = st.text_input("Page address (optional)")

if file:
    shot = Image.open(file)
    st.image(shot)
    try:
        result = check(shot, url)
    except ValueError as error:
        st.error(str(error))
        st.stop()
    show = {"Safe": st.success, "Suspicious": st.error}.get(result["verdict"], st.warning)
    show(f"{result['verdict']}: {result['reason']}")
    st.metric("Closest match", result["best"]["bank"], f"{result['best']['similarity']}% similar", delta_color="off")
    st.table(result["all"])
