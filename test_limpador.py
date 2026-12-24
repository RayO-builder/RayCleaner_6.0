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
from limpador import Alvo, Categoria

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
