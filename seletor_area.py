from __future__ import annotations

import tkinter as tk


class Seletor:

    def __init__(self, master=None):
        self.coordenadas = None
        self._criou_root = master is None

        if master is None:
            self.root = tk.Tk()
            self.janela = self.root
        else:
            self.root = master
            self.janela = tk.Toplevel(master)

        self.janela.title("Selecionar área")
        self.janela.attributes("-fullscreen", True)
        self.janela.attributes("-topmost", True)
        self.janela.attributes("-alpha", 0.30)
        self.janela.config(bg="black", cursor="cross")
        self.janela.focus_force()

        self.canvas = tk.Canvas(self.janela, cursor="cross", bg="black", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)

        self.canvas.bind("<ButtonPress-1>", self.ao_clicar)
        self.canvas.bind("<B1-Motion>", self.ao_arrastar)
        self.canvas.bind("<ButtonRelease-1>", self.ao_soltar)
        self.janela.bind("<Escape>", self.cancelar)

        self.retangulo = None
        self.x_inicio = 0
        self.y_inicio = 0

        aviso = "Arraste a área do TEXTO da visual novel. ESC cancela."
        self.canvas.create_text(
            40,
            35,
            text=aviso,
            fill="white",
            font=("Arial", 18, "bold"),
            anchor="w",
        )

    def ao_clicar(self, event):
        self.x_inicio = event.x
        self.y_inicio = event.y
        self.retangulo = self.canvas.create_rectangle(
            self.x_inicio,
            self.y_inicio,
            event.x,
            event.y,
            outline="red",
            width=3,
        )

    def ao_arrastar(self, event):
        if self.retangulo is not None:
            self.canvas.coords(self.retangulo, self.x_inicio, self.y_inicio, event.x, event.y)

    def ao_soltar(self, event):
        x_fim, y_fim = event.x, event.y

        esquerda = min(self.x_inicio, x_fim)
        topo = min(self.y_inicio, y_fim)
        direita = max(self.x_inicio, x_fim)
        baixo = max(self.y_inicio, y_fim)

        if direita - esquerda >= 20 and baixo - topo >= 20:
            self.coordenadas = (esquerda, topo, direita, baixo)

        self.janela.destroy()

    def cancelar(self, _event=None):
        self.coordenadas = None
        self.janela.destroy()

    def executar(self):
        if self._criou_root:
            self.janela.mainloop()
        else:
            self.root.wait_window(self.janela)
        return self.coordenadas


def obter_area_selecionada(master=None):
    seletor = Seletor(master=master)
    return seletor.executar()
