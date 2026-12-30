"""Launch a separate guest window. No local show or DMX engine is opened."""
import tkinter as tk

if __package__:
    from .team_guest import TeamGuest
    from .team_transport import connect
else:
    from team_guest import TeamGuest
    from team_transport import connect


def main():
    root = tk.Tk()
    TeamGuest(root, connect)
    root.mainloop()


if __name__ == "__main__":
    main()
