"""Yoğuşma projesinin Streamlit arayüzü."""

from pathlib import Path

import streamlit as st

from runtime.dashboard import compare, experiments, history, monitor
from runtime.mode import is_viewer

st.set_page_config(page_title='Yoğuşma izleme', layout='wide')
st.html(Path(__file__).with_name('dashboard.css'))
st.sidebar.markdown('## Yoğuşma izleme')
pages = {'İzleme': monitor, 'Deney yönetimi': experiments, 'Geçmiş kayıtlar': history,
         'Yöntem karşılaştırması': compare}
if is_viewer():
    del pages['Deney yönetimi']
    # Model arama raporları yerel makinede üretilir; canlı sitede olmadığında sayfa boş kalır.
    if not Path(__file__).with_name('data').joinpath('processed/parameter_search/parameter_search_report.json').is_file():
        del pages['Yöntem karşılaştırması']
page = st.sidebar.radio('Ekran', tuple(pages), label_visibility='collapsed')
pages[page]()
