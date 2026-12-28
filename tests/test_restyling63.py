# -*- coding: utf-8 -*-
"""Restyling 63: compatibilità iPhone.

Correzioni emerse da un collaudo su iPhone (emulazione mobile):
- fine percorso: "Avanti" sembrava bloccato perche' scrollIntoView smooth
  dentro #stage (overflow:auto annidato) non parte su iOS; ora si scrolla
  direttamente il contenitore, con ripiego se lo smooth non parte;
- menu a discesa: a <=440px left:0 li faceva uscire fuori schermo e allargava
  il layout viewport;
- pallini di navigazione: width 9px + border 5px + border-box + padding-box
  lasciava il padding-box a 0 e i pallini non venivano dipinti;
- #sinput a 14.5px faceva zoomare iOS al focus (ora 16px);
- header a 320px in overflow (titolo collassato): regole <=360px;
- safe-area su pannelli fissi/overlay quando l'app e' installata in Home;
- -webkit-mask-image per Safari iOS < 15.4;
- fallback iOS < 16.2 mancanti per .modghost, #ovbox, #cfbox;
- stampa: titolo della lezione (non "N/M · slide"), charset/viewport/pulsante
  manuale anche nel report docente;
- fallback senza JS: controlli del player nascosti, banner con accenti corretti;
- status bar iOS 'default' (leggibile anche con tema chiaro)."""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "tools"))
sys.path.insert(0, str(BASE / "src"))

PLAYER_CSS = (BASE / "tools" / "player_assets" / "base.css").read_text(encoding="utf-8")
PLAYER_JS = (BASE / "tools" / "player_assets" / "main.js").read_text(encoding="utf-8")
TEMPLATE = (BASE / "tools" / "player_template.py").read_text(encoding="utf-8")
EXPORT = (BASE / "tools" / "export_single.py").read_text(encoding="utf-8")


def test_fine_percorso_scrolla_stage_senza_scrollintoview():
    assert "function vaiAlRiepilogo()" in PLAYER_JS
    assert "stage.scrollTo({ top: top, behavior: REDUCED_MOTION ? 'auto' : 'smooth' })" in PLAYER_JS
    assert "stage.scrollTop = top" in PLAYER_JS
    assert "else vaiAlRiepilogo();" in PLAYER_JS
    assert "'🏁 Vedi risultati'" in PLAYER_JS
    # il vecchio handler con scrollIntoView diretto non deve tornare
    assert "const f = document.querySelector('#slide .fin')" not in PLAYER_JS


def test_menu_mobile_non_esce_dallo_schermo():
    assert "#hdrop, #actdrop { right: auto; left: 0; }" not in PLAYER_CSS
    assert "#hdrop, #actdrop {" in PLAYER_CSS
    assert "position: absolute; right: 0; top: calc(100% + 8px);" in PLAYER_CSS


def test_pallini_visibili_e_input_senza_zoom():
    blocco = PLAYER_CSS.split("#dots button {")[1].split("}")[0]
    assert "width: 19px; height: 19px;" in blocco
    assert "border: 5px solid transparent;" in blocco
    assert "font-size: 16px" in PLAYER_CSS.split("#sinput {")[1].split("}")[0]


def test_header_320px_e_safe_area():
    assert "@media (max-width: 360px)" in PLAYER_CSS
    assert "#score { display: none; }" in PLAYER_CSS
    for calc in ("top: calc(50px + env(safe-area-inset-top))",
                 "top: calc(54px + env(safe-area-inset-top))",
                 "bottom: calc(80px + env(safe-area-inset-bottom))",
                 "bottom: calc(74px + env(safe-area-inset-bottom))",
                 "inset: auto calc(14px + env(safe-area-inset-right)) calc(74px + env(safe-area-inset-bottom)) auto"):
        assert calc in PLAYER_CSS, calc
    coarse = PLAYER_CSS.split("@media (pointer: coarse)")[1].split("@media")[0]
    assert ".hbtn::before" in coarse


def test_safari_ios_15_e_16_1():
    assert "-webkit-mask-image" in PLAYER_CSS
    sezione = PLAYER_CSS.rsplit("@supports not (color: color-mix", 1)[1]
    assert "#ovbox, #cfbox { background: var(--bg); }" in sezione
    assert "#slide .modghost { color: rgba(228, 115, 77, .11); }" in sezione


def test_js_accessibilita_e_stampe():
    assert "aria-expanded" in PLAYER_JS.split("function headerMenu()")[0] + PLAYER_JS.split("function headerMenu()")[1].split("})();")[0]
    assert "card.tabIndex = 0;" in PLAYER_JS and "card.setAttribute('role', 'button')" in PLAYER_JS
    assert "z.tabIndex = 0;" in PLAYER_JS
    assert "const escTitle = escHtml(data.titolo || document.title);" in PLAYER_JS
    assert "<meta charset=\"utf-8\">" in PLAYER_JS
    # report docente: pulsante stampa manuale anche nel popup
    assert "noprint" in PLAYER_JS.split("function exportReport")[1].split("function")[0]


def test_fallback_iphone_e_meta():
    assert "mobile-web-app-capable" in TEMPLATE
    assert 'apple-mobile-web-app-status-bar-style" content="default"' in TEMPLATE
    assert "black-translucent" not in TEMPLATE
    assert "_IPH_NOSCRIPT_HIDE" in EXPORT
    assert "iph-noscript-hide" in EXPORT
    assert "questa è la versione" in EXPORT
    assert "le attività interattive" in EXPORT


# ----------------------------------------------- report alla livrea attuale
def test_refresh_report_aggiorna_un_css_vecchio(tmp_path):
    """Un report gia' in livrea ma con CSS precedente viene riscritto con
    quello attuale, conservando statistiche e testo extra."""
    from tools import report_style
    from tools.common import refresh_report, write_report
    write_report(tmp_path, [], {"slide": 4, "quiz": 2}, "nota di prova")
    p = tmp_path / "report.html"
    raw = p.read_text(encoding="utf-8")
    assert report_style.REPORT_CSS in raw
    p.write_text(raw.replace(report_style.REPORT_CSS, "/* vecchio foglio */"),
                 encoding="utf-8")
    assert refresh_report(tmp_path) is True
    nuovo = p.read_text(encoding="utf-8")
    assert report_style.REPORT_CSS in nuovo
    assert "<b>4</b>" in nuovo and "nota di prova" in nuovo
    assert refresh_report(tmp_path) is False  # seconda passata: nulla da fare


def test_refresh_report_conserva_gli_errori(tmp_path):
    from tools import report_style
    from tools.common import refresh_report, write_report
    write_report(tmp_path, ["slide 1: prova"], {"slide": 1})
    p = tmp_path / "report.html"
    p.write_text(p.read_text(encoding="utf-8").replace(
        report_style.REPORT_CSS, "/* vecchio */"), encoding="utf-8")
    assert refresh_report(tmp_path) is True
    out = p.read_text(encoding="utf-8")
    assert "Generata con avvisi" in out
    assert "<li>slide 1: prova</li>" in out


def test_refresh_report_delega_il_formato_vecchio(tmp_path):
    """Sul formato semplice (pre-livrea) fa lo stesso lavoro di restyle_report."""
    from tools.common import refresh_report
    old = ('<html><body><h1>✓ Lezione pronta</h1><table><tr><td>slide</td>'
           '<td>3</td></tr></table><h3>Dettagli</h3><p>VALIDAZIONE OK.</p>'
           '</body></html>')
    (tmp_path / "report.html").write_text(old, encoding="utf-8")
    assert refresh_report(tmp_path) is True
    assert "tablewrap" in (tmp_path / "report.html").read_text(encoding="utf-8")


def test_rigenera_player_riporta_i_report_alla_livrea(tmp_path):
    import player_template as pt
    import rigenera_player
    from tools import report_style
    from tools.common import write_report
    d = tmp_path / "Prova_lesson"
    d.mkdir()
    (d / "lesson-data.js").write_text(
        'window.LESSON_DATA = {"titolo": "Prova", "slides": []};\n',
        encoding="utf-8")
    pt.write_player(d, "Prova", tema="dark")
    write_report(d, [], {"slide": 3})
    p = d / "report.html"
    p.write_text(p.read_text(encoding="utf-8").replace(
        report_style.REPORT_CSS, "/* vecchio */"), encoding="utf-8")
    ok, _msg = rigenera_player.rigenera(tmp_path, log=lambda _m: None)
    assert ok
    assert report_style.REPORT_CSS in p.read_text(encoding="utf-8")

