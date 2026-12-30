"""Testes do motor. Usam só pastas temporárias próprias: python -m unittest"""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import limpador
from limpador import Alvo, Categoria, Parte

MB = 1024 * 1024


class TesteLimpeza(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.alvo = self.base / "alvo"
        self.alvo.mkdir()

    def cat(self, **kw):
        return Categoria("teste", "Teste", "", lambda: [Alvo(self.alvo, **kw)])

    def criar(self, rel, tamanho=MB):
        arq = self.alvo / rel
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_bytes(b"x" * tamanho)
        return arq

    def test_arquivo_em_uso_nao_interrompe_a_pasta(self):
        for n in "abcdef":
            self.criar(f"sub/{n}.bin")
        with open(self.alvo / "sub/c.bin", "rb"):
            res = limpador.limpar(self.cat())
        self.assertEqual((res.bytes, res.arquivos, res.ignorados), (5 * MB, 5, 1))
        self.assertEqual([p.name for p in (self.alvo / "sub").iterdir()], ["c.bin"])

    def test_analise_nao_apaga_e_bate_com_a_limpeza(self):
        self.criar("a.bin")
        self.criar("x/y/b.bin")
        previsto = limpador.analisar(self.cat())
        self.assertTrue((self.alvo / "x/y/b.bin").exists())
        feito = limpador.limpar(self.cat())
        self.assertEqual(previsto.bytes, feito.bytes)
        self.assertEqual(list(self.alvo.iterdir()), [])

    def test_poupa_arquivos_recentes(self):
        self.criar("novo.bin")
        self.assertEqual(limpador.limpar(self.cat(idade_minima=3600)).arquivos, 0)
        with mock.patch.object(limpador.time, "time", return_value=time.time() + 7200):
            self.assertEqual(limpador.limpar(self.cat(idade_minima=3600)).arquivos, 1)

    def test_nao_apaga_a_pasta_do_proprio_exe(self):
        proprio = self.criar("_MEI123/python.dll")
        self.criar("_MEI999/velho.dll")
        with mock.patch.object(sys, "_MEIPASS", str(proprio.parent), create=True):
            limpador.limpar(self.cat())
        self.assertEqual(list(self.alvo.rglob("*.dll")), [proprio])

    def test_nao_apaga_a_pasta_onde_o_app_foi_extraido(self):
        exe = self.criar("RayCleaner6/RayCleaner6.exe")
        dll = self.criar("RayCleaner6/_internal/python.dll")
        with (
            mock.patch.object(sys, "_MEIPASS", str(dll.parent), create=True),
            mock.patch.object(sys, "executable", str(exe)),
        ):
            limpador.limpar(self.cat())
        self.assertTrue(exe.exists() and dll.exists())

    def test_nao_segue_juncoes(self):
        fora = self.base / "fora"
        fora.mkdir()
        (fora / "importante.txt").write_text("x")
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(self.alvo / "j"), str(fora)],
            check=True,
            capture_output=True,
        )
        limpador.limpar(self.cat())
        self.assertTrue((fora / "importante.txt").exists())

    def test_recentes_so_apaga_atalhos(self):
        self.criar("doc.lnk", 10)
        fixado = self.criar("AutomaticDestinations/fixados.lnk", 10)
        outro = self.criar("desktop.ini", 10)
        limpador.limpar(self.cat(padrao="*.lnk", recursivo=False))
        self.assertFalse((self.alvo / "doc.lnk").exists())
        self.assertTrue(fixado.exists() and outro.exists())

    def test_apaga_somente_leitura(self):
        os.chmod(self.criar("ro.bin"), 0o444)
        self.assertEqual(limpador.limpar(self.cat()).arquivos, 1)

    def test_cancelar(self):
        self.criar("a.bin")
        parar = threading.Event()
        parar.set()
        self.assertEqual(limpador.limpar(self.cat(), parar).arquivos, 0)

    def test_recusa_pastas_perigosas(self):
        for p in (Path("C:\\"), Path.home(), Path.home().parent, limpador.WINDOWS):
            self.assertFalse(limpador._pasta_segura(p), p)
        self.assertTrue(limpador._pasta_segura(self.alvo))

    def test_pasta_do_windows_so_com_nome_exato(self):
        seguro = limpador._alvo_seguro
        self.assertTrue(seguro(Alvo(limpador.WINDOWS, "MEMORY.DMP", False)))
        self.assertFalse(seguro(Alvo(limpador.WINDOWS, "*.DMP", False)))
        self.assertFalse(seguro(Alvo(limpador.WINDOWS, "MEMORY.DMP", True)))
        self.assertFalse(seguro(Alvo(Path.home(), "a.txt", False)))

    def test_padrao_recursivo_preserva_pastas_e_outros_arquivos(self):
        falha = self.criar("WATCHDOG/a.dmp")
        outro = self.criar("WATCHDOG/a.txt")
        limpador.limpar(self.cat(padrao="*.dmp"))
        self.assertFalse(falha.exists())
        self.assertTrue(outro.exists())
        self.criar("VAZIA/b.dmp")
        limpador.limpar(self.cat(padrao="*.dmp"))
        self.assertTrue((self.alvo / "VAZIA").is_dir())

    def test_partes(self):
        for n in "abc":
            self.criar(f"{n}/x.bin")

        def parte(n, **kw):
            return Parte(n, n.upper(), lambda: [Alvo(self.alvo / n)], **kw)

        cat = Categoria(
            "teste",
            "Teste",
            "",
            partes=(
                parte("a"),
                parte("b", exes=("aberto.exe",)),
                parte("c", precisa_admin=True),
            ),
        )
        with (
            mock.patch.object(limpador, "_processos_abertos", lambda: {"aberto.exe"}),
            mock.patch.object(limpador, "is_admin", lambda: False),
        ):
            res = limpador.analisar(cat)
            self.assertEqual((res.arquivos, res.abertos), (1, ["B"]))
            self.assertEqual(len(res.notas), 1)
            res = limpador.limpar(cat, fora=frozenset("a"))
            self.assertEqual(res.arquivos, 0)
        self.assertEqual(len(list(self.alvo.rglob("*.bin"))), 3)

    def test_lista_processos(self):
        self.assertIn(Path(sys.executable).name.lower(), limpador._processos_abertos())

    def test_historico(self):
        arq = self.base / "h.json"
        arq.write_text('{"total_bytes": 100}')  # formato da versão anterior
        with mock.patch.object(limpador, "ARQUIVO_HISTORICO", arq):
            self.assertEqual(limpador.ler_registros(), [])
            limpador.somar_historico(0)
            limpador.somar_historico(5)
            self.assertEqual(limpador.somar_historico(7, agendada=True), 112)
            registros = limpador.ler_registros()
        self.assertEqual([r["bytes"] for r in registros], [7, 5])
        self.assertTrue(registros[0]["agendada"])

    def test_partes_salvas_junto_com_o_tema(self):
        with mock.patch.object(limpador, "ARQUIVO_CONFIG", self.base / "c.json"):
            limpador.salvar_tema("azul")
            limpador.salvar_partes_fora({"sobras": frozenset(["teams"]), "x": frozenset()})
            self.assertEqual(limpador.ler_partes_fora(), {"sobras": {"teams"}})
            self.assertEqual(limpador.ler_tema(), "azul")

    def test_tema_salvo(self):
        arq = self.base / "cfg/config.json"
        with mock.patch.object(limpador, "ARQUIVO_CONFIG", arq):
            self.assertEqual(limpador.ler_tema(), "")
            limpador.salvar_tema("roxo")
            self.assertEqual(limpador.ler_tema(), "roxo")
            arq.write_text("estragado", encoding="utf-8")
            self.assertEqual(limpador.ler_tema(), "")

    def test_lista_o_disco_do_windows(self):
        discos = {d.letra: d for d in limpador.listar_discos()}
        principal = discos[limpador.WINDOWS.drive.upper()]
        self.assertEqual(principal.ocupado + principal.livre, principal.total)

    def test_formatar(self):
        self.assertEqual(limpador.formatar_tamanho(0), "0 B")
        self.assertEqual(limpador.formatar_tamanho(1.5 * MB), "1,5 MB")
        self.assertEqual(limpador.formatar_tamanho(2 * 1024 * MB), "2,00 GB")
        self.assertEqual(limpador.formatar_tamanho(1863 * 1024 * MB), "1,82 TB")


if __name__ == "__main__":
    unittest.main()
