import io
from datetime import date
from urllib.error import HTTPError

import pytest
from tenacity import stop_after_attempt, wait_none

from mfl import cli, cnpj_baixar, db, ops, ui


def test_mes_nao_publicado_nao_repete_404(monkeypatch):
    chamadas = []

    def nao_publicado(*args, **kwargs):
        chamadas.append(1)
        raise HTTPError("https://exemplo.invalid/2026-12", 404, "Not Found", None, None)

    monkeypatch.setattr(cnpj_baixar, "urlopen", nao_publicado)
    with pytest.raises(HTTPError) as erro:
        cnpj_baixar.listar("2026-12")
    assert erro.value.code == 404 and len(chamadas) == 1


def test_publicacao_incompleta_nao_substitui_base(monkeypatch):
    xml = (b"<d:response><d:href>/2026-12/Cnaes.zip</d:href>"
           b"<d:getcontentlength>3</d:getcontentlength></d:response>")
    monkeypatch.setattr(cnpj_baixar, "urlopen", lambda pedido, timeout: io.BytesIO(xml))
    listar_uma_vez = cnpj_baixar.listar.retry_with(stop=stop_after_attempt(1), wait=wait_none())
    with pytest.raises(RuntimeError, match="incompleto: faltam Empresas0.zip"):
        listar_uma_vez("2026-12")


def test_download_reusa_zip_completo_e_retoma_parcial(tmp_path, monkeypatch):
    (tmp_path / "Cnaes.zip").write_bytes(b"abc")
    (tmp_path / "Empresas0.zip.part").write_bytes(b"ab")
    monkeypatch.setattr(cnpj_baixar, "listar", lambda mes: pytest.fail("manifesto já foi lido"))
    chamados = []

    class Resposta(io.BytesIO):
        status = 206

    def baixar_restante(pedido, timeout):
        chamados.append(pedido.get_header("Range"))
        return Resposta(b"cde")

    monkeypatch.setattr(cnpj_baixar, "urlopen", baixar_restante)
    prontos = cnpj_baixar.baixar("2026-12", tmp_path, {"Cnaes.zip": 3, "Empresas0.zip": 5})
    assert {p.name for p in prontos} == {"Cnaes.zip", "Empresas0.zip"}
    assert chamados == ["bytes=2-"]
    assert (tmp_path / "Empresas0.zip").read_bytes() == b"abcde"


def test_download_finaliza_parcial_completo_sem_requisicao(tmp_path, monkeypatch):
    (tmp_path / "Cnaes.zip.part").write_bytes(b"abc")
    monkeypatch.setattr(cnpj_baixar, "urlopen", lambda *a, **kw: pytest.fail("arquivo já está completo"))
    cnpj_baixar.baixar("2026-12", tmp_path, {"Cnaes.zip": 3})
    assert (tmp_path / "Cnaes.zip").read_bytes() == b"abc"


def test_rotina_preserva_zips_ate_importacao_terminar(tmp_path, monkeypatch):
    conectar = db.conectar
    con = conectar(tmp_path / "leads.db")
    mes = date.today().strftime("%Y-%m")
    con.execute("INSERT INTO estado VALUES ('cnpj_mes', 'anterior', '2026-01-01')")
    con.execute("INSERT INTO estado VALUES ('cnpj_aguardando', ?, '2026-01-01')", (mes,))
    con.commit()
    monkeypatch.setattr(cli.db, "conectar", lambda caminho=None: con)
    monkeypatch.setattr(cli.db, "RAIZ", tmp_path)
    monkeypatch.setattr(ops, "RAIZ", tmp_path)
    monkeypatch.setattr(cli.log, "configurar", lambda nome: None)
    monkeypatch.setattr(cnpj_baixar, "listar", lambda mes: {"Cnaes.zip": 3})
    gravacoes = []

    def baixar(mes, pasta, arquivos):
        pasta.mkdir(parents=True, exist_ok=True)
        zip_ = pasta / "Cnaes.zip"
        if not zip_.exists():
            zip_.write_bytes(b"abc")
            gravacoes.append(1)

    monkeypatch.setattr(cnpj_baixar, "baixar", baixar)
    monkeypatch.setattr(cli, "cmd_cnpj_etl", lambda mes, manter_zips: manter_zips or pytest.fail("ZIP removido cedo"))
    falhar = [True]

    def importar():
        if falhar[0]:
            falhar[0] = False
            raise RuntimeError("falha de teste após ETL")

    monkeypatch.setattr(cli, "cmd_cnpj_icp", importar)
    monkeypatch.setattr(cli.score, "recalcular", lambda con, hoje: None)
    with pytest.raises(RuntimeError, match="falha de teste"):
        cli.cmd_cnpj_mensal()
    assert (tmp_path / "data/cnpj/raw" / mes / "Cnaes.zip").exists()
    assert con.execute("SELECT valor FROM estado WHERE chave='cnpj_mes'").fetchone()[0] == "anterior"

    cli.cmd_cnpj_mensal()
    assert gravacoes == [1]
    assert not (tmp_path / "data/cnpj/raw" / mes / "Cnaes.zip").exists()
    assert con.execute("SELECT valor FROM estado WHERE chave='cnpj_mes'").fetchone()[0] == mes
    assert con.execute("SELECT 1 FROM estado WHERE chave='cnpj_aguardando'").fetchone() is None


def test_404_mantem_base_e_aparece_como_aguardando(tmp_path, monkeypatch):
    conectar = db.conectar
    con = conectar(tmp_path / "leads.db")
    con.execute("INSERT INTO estado VALUES ('cnpj_mes', '2026-11', '2026-11-24')")
    con.commit()
    monkeypatch.setattr(cli.db, "conectar", lambda caminho=None: con)
    monkeypatch.setattr(ops, "RAIZ", tmp_path)
    monkeypatch.setattr(cli.log, "configurar", lambda nome: None)
    monkeypatch.setattr(cnpj_baixar, "listar", lambda mes: (_ for _ in ()).throw(
        HTTPError("https://exemplo.invalid", 404, "Not Found", None, None)))
    cli.cmd_cnpj_mensal()
    assert con.execute("SELECT valor FROM estado WHERE chave='cnpj_mes'").fetchone()[0] == "2026-11"
    assert con.execute("SELECT valor FROM estado WHERE chave='cnpj_aguardando'").fetchone()[0] == date.today().strftime("%Y-%m")
    con.close()
    monkeypatch.setattr(cli.db, "conectar", conectar)
    pagina = ui.criar_app(tmp_path / "leads.db").test_client().get("/coleta").get_data(as_text=True)
    assert "Aguardando publicação do mês" in pagina
    assert "Última base importada: 11/2026" in pagina
