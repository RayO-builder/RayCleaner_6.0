"""Testes da otimização. Usam uma chave de registro e uma tarefa só de teste."""

import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock
import uuid
import winreg

import limpador
import otimizador as ot


class TesteInicio(unittest.TestCase):
    def setUp(self):
        self.base = rf"Software\RayCleanerTeste-{uuid.uuid4().hex}"
        self.addCleanup(self._apagar, self.base)
        self.run = self.base + r"\Run"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.run) as k:
            winreg.SetValueEx(k, "App", 0, winreg.REG_SZ, r"C:\app.exe")
            winreg.SetValueEx(k, "SecurityHealth", 0, winreg.REG_SZ, "x")
        for nome, valor in {
            "CHAVES_INICIO": ((ot.HKCU, self.run, "Run"),),
            "PASTAS_INICIO": (),
            "_APROVADOS": self.base + r"\Aprovados",
        }.items():
            p = mock.patch.object(ot, nome, valor)
            p.start()
            self.addCleanup(p.stop)

    def _apagar(self, caminho):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, caminho) as k:
            subs = [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
        for s in subs:
            self._apagar(rf"{caminho}\{s}")
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, caminho)

    def test_desliga_e_religa_sem_apagar(self):
        (item,) = ot.listar_inicio()  # o ícone da Segurança fica de fora
        self.assertEqual((item.nome, item.ligado), ("App", True))
        self.assertTrue(ot.mudar_inicio(item, False))
        self.assertFalse(ot.listar_inicio()[0].ligado)
        self.assertEqual(ot.listar_inicio()[0].comando, r"C:\app.exe")
        self.assertTrue(ot.mudar_inicio(item, True))
        self.assertTrue(ot.listar_inicio()[0].ligado)

    def test_marcas_do_windows(self):
        self.assertTrue(ot._ligado(None))
        self.assertTrue(ot._ligado(bytes([6]) + bytes(11)))
        self.assertFalse(ot._ligado(bytes([3]) + bytes(11)))

    def test_nome_sem_codigo(self):
        i = ot.Inicio(ot.HKCU, "Run", "MicrosoftEdgeAutoLaunch_" + "A1" * 16, "", True)
        self.assertEqual(i.nome, "MicrosoftEdge")


class TesteGrandes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        (self.base / "sub").mkdir()
        for nome, tam in (("a", 10), ("sub/b", 300), ("c", 200)):
            (self.base / nome).write_bytes(b"x" * tam)

    def test_ordena_e_respeita_o_minimo(self):
        r = ot.procurar_grandes(self.base, threading.Event(), minimo=100)
        self.assertEqual([(t, Path(c).name) for t, c in r], [(300, "b"), (200, "c")])

    def test_limita_a_quantidade(self):
        with mock.patch.object(ot, "MAXIMO_GRANDES", 1):
            r = ot.procurar_grandes(self.base, threading.Event(), minimo=1)
        self.assertEqual([t for t, _ in r], [300])

    def test_cancela(self):
        parar = threading.Event()
        parar.set()
        self.assertEqual(ot.procurar_grandes(self.base, parar, minimo=1), [])


class TesteApagar(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        (self.base / "jogo/dados").mkdir(parents=True)
        (self.base / "jogo/dados/a.bin").write_bytes(b"x" * 30)
        (self.base / "jogo/b.bin").write_bytes(b"x" * 12)

    def test_recusa_o_que_e_importante(self):
        casa = Path.home()
        for p in (
            Path("C:\\"),
            limpador.WINDOWS,
            limpador.WINDOWS / "System32",
            Path(os.environ["ProgramFiles"]),
            Path(os.environ["ProgramFiles"]) / "Programa/x.exe",
            limpador.PROGRAMDATA,
            limpador.LOCAL,
            casa,
            casa.parent,
            casa.parent / "Outra pessoa",
            casa / "AppData",
            casa / "Downloads",
            casa / "Documents",
            Path(ot.__file__).parent,
        ):
            self.assertTrue(ot.motivo_protegido(str(p)), p)

    def test_libera_o_que_e_comum(self):
        for p in (Path.home() / "Downloads/filme.mkv", self.base / "jogo"):
            self.assertEqual(ot.motivo_protegido(str(p)), "", p)

    def test_pasta_pessoal_mudada_de_lugar(self):
        with mock.patch.object(ot, "_pastas_pessoais", lambda: {self.base / "jogo/dados"}):
            self.assertTrue(ot.motivo_protegido(str(self.base / "jogo/dados")))
            self.assertTrue(ot.motivo_protegido(str(self.base / "jogo")))

    def test_mede_a_pasta(self):
        medida = ot.medir_pasta(str(self.base / "jogo"), threading.Event())
        self.assertEqual(medida, (42, 2))

    def test_protegido_nunca_chega_ao_windows(self):
        with mock.patch.object(ot, "_enviar_a_lixeira") as enviar:
            self.assertFalse(ot.mandar_para_lixeira(str(limpador.WINDOWS)))
            self.assertFalse(ot.mandar_para_lixeira(str(self.base / "nada")))
        enviar.assert_not_called()

    def test_so_confirma_se_sumiu(self):
        with mock.patch.object(ot, "_enviar_a_lixeira", return_value=True):
            self.assertFalse(ot.mandar_para_lixeira(str(self.base / "jogo")))


class TesteAgenda(unittest.TestCase):
    def test_cria_troca_e_remove_a_tarefa(self):
        nome = f"RayCleaner teste {uuid.uuid4().hex}"
        self.addCleanup(ot.agendar, ot.DESLIGADA, nome)
        longe = "2099-01-01T12:00:00"  # a tarefa de teste nunca chega a rodar
        self.assertEqual(ot.ler_agenda(nome), ot.DESLIGADA)
        for freq in (ot.SEMANAL, ot.MENSAL):
            self.assertTrue(ot.agendar(freq, nome, longe))
            self.assertEqual(ot.ler_agenda(nome), freq)
        self.assertTrue(ot.agendar(ot.DESLIGADA, nome))
        self.assertEqual(ot.ler_agenda(nome), ot.DESLIGADA)

    def test_agendada_so_limpa_o_seguro(self):
        feitas = []

        def limpar(cat):
            feitas.append(cat.id)
            return limpador.Resultado(bytes=5)

        with (
            mock.patch.object(limpador, "limpar", limpar),
            mock.patch.object(limpador, "somar_historico") as somar,
        ):
            self.assertEqual(ot.limpeza_agendada(), 10)
        self.assertEqual(feitas, ["temp_usuario", "erros"])
        somar.assert_called_once_with(10, agendada=True)


if __name__ == "__main__":
    unittest.main()
