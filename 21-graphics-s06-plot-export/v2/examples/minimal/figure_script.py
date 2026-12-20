"""Minimal plotting script defining make_figure() for the local export example."""
import matplotlib.pyplot as plt


def make_figure():
    fig, ax = plt.subplots(figsize=(3.5, 2.5))
    x = [0, 1, 2, 3, 4, 5]
    y = [0.0, 0.6, 1.1, 1.5, 1.8, 2.0]
    ax.plot(x, y, color="#1f4e79", linewidth=1.0, label="signal")
    ax.set_xlabel("Time (h)")
    ax.set_ylabel("Signal (a.u.)")
    ax.set_title("Minimal export example")
    ax.legend(frameon=False)
    ax.grid(True, linewidth=0.4, alpha=0.4)
    fig.tight_layout()
    return fig
