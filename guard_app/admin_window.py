from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from .database import GuardDatabase


class AdminWindow:
    """Small local admin console for teams, laptops, members and NFC cards."""

    def __init__(self, parent: tk.Misc, database: GuardDatabase, on_data_changed):
        self.database = database
        self.on_data_changed = on_data_changed
        self.window = tk.Toplevel(parent)
        self.window.title("Smart Laptop Guard — Team & Member Management")
        self.window.geometry("940x680")
        self.window.minsize(820, 590)
        self.window.transient(parent)

        self.team_labels: dict[str, str] = {}
        self.laptop_selection: str | None = None
        self.member_selection: str | None = None

        self._build_ui()
        self.refresh_all()

    def _build_ui(self) -> None:
        outer = ttk.Frame(self.window, padding=14)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="TEAM & MEMBER MANAGEMENT", font=("Segoe UI", 17, "bold")).pack(anchor="w")
        ttk.Label(
            outer,
            text="Create teams, assign laptops, register NFC cards and control member access.",
            foreground="#555555",
        ).pack(anchor="w", pady=(2, 12))

        self.notebook = ttk.Notebook(outer)
        self.notebook.pack(fill="both", expand=True)
        self.teams_tab = ttk.Frame(self.notebook, padding=10)
        self.members_tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(self.teams_tab, text="Teams & Laptops")
        self.notebook.add(self.members_tab, text="Members & NFC Cards")
        self._build_teams_tab()
        self._build_members_tab()

        self.status_var = tk.StringVar(value="Changes are saved to the local SQLite database.")
        ttk.Label(outer, textvariable=self.status_var, foreground="#555555").pack(anchor="w", pady=(9, 0))

    def _build_teams_tab(self) -> None:
        tab = self.teams_tab
        team_box = ttk.LabelFrame(tab, text="Teams", padding=9)
        team_box.pack(fill="both", expand=True, pady=(0, 10))
        columns = ("team_id", "team_name", "members", "laptops")
        self.teams_tree = ttk.Treeview(team_box, columns=columns, show="headings", height=6)
        for key, label, width in [
            ("team_id", "Team ID", 130), ("team_name", "Team name", 220),
            ("members", "Members", 100), ("laptops", "Laptops", 100),
        ]:
            self.teams_tree.heading(key, text=label)
            self.teams_tree.column(key, width=width, anchor="w")
        self.teams_tree.pack(side="left", fill="both", expand=True)
        self.teams_tree.bind("<<TreeviewSelect>>", self._on_team_selected)
        team_scroll = ttk.Scrollbar(team_box, orient="vertical", command=self.teams_tree.yview)
        self.teams_tree.configure(yscrollcommand=team_scroll.set)
        team_scroll.pack(side="right", fill="y")

        team_form = ttk.LabelFrame(tab, text="Create a team", padding=9)
        team_form.pack(fill="x", pady=(0, 10))
        self.team_id_var = tk.StringVar()
        self.team_name_var = tk.StringVar()
        row = ttk.Frame(team_form)
        row.pack(fill="x")
        ttk.Label(row, text="Team ID").pack(side="left")
        ttk.Entry(row, textvariable=self.team_id_var, width=18).pack(side="left", padx=(6, 16))
        ttk.Label(row, text="Team name").pack(side="left")
        ttk.Entry(row, textvariable=self.team_name_var, width=28).pack(side="left", padx=6)
        ttk.Button(row, text="Add team", command=self._add_team).pack(side="left", padx=(8, 0))
        ttk.Button(row, text="Update selected name", command=self._update_team).pack(side="left", padx=8)
        ttk.Button(row, text="Delete selected team", command=self._delete_team).pack(side="left")

        laptop_box = ttk.LabelFrame(tab, text="Laptop assignments", padding=9)
        laptop_box.pack(fill="both", expand=True)
        laptop_columns = ("laptop_id", "laptop_name", "team_id", "team_name")
        self.laptops_tree = ttk.Treeview(laptop_box, columns=laptop_columns, show="headings", height=5)
        for key, label, width in [
            ("laptop_id", "Laptop ID", 130), ("laptop_name", "Laptop name", 220),
            ("team_id", "Team ID", 120), ("team_name", "Assigned team", 180),
        ]:
            self.laptops_tree.heading(key, text=label)
            self.laptops_tree.column(key, width=width, anchor="w")
        self.laptops_tree.pack(side="left", fill="both", expand=True)
        laptop_scroll = ttk.Scrollbar(laptop_box, orient="vertical", command=self.laptops_tree.yview)
        self.laptops_tree.configure(yscrollcommand=laptop_scroll.set)
        laptop_scroll.pack(side="right", fill="y")
        self.laptops_tree.bind("<<TreeviewSelect>>", self._on_laptop_selected)

        laptop_form = ttk.Frame(tab)
        laptop_form.pack(fill="x", pady=(8, 0))
        self.laptop_id_var = tk.StringVar()
        self.laptop_name_var = tk.StringVar()
        self.laptop_team_var = tk.StringVar()
        ttk.Label(laptop_form, text="New laptop ID").grid(row=0, column=0, sticky="w")
        ttk.Entry(laptop_form, textvariable=self.laptop_id_var, width=15).grid(row=0, column=1, padx=(5, 12))
        ttk.Label(laptop_form, text="Laptop name").grid(row=0, column=2, sticky="w")
        ttk.Entry(laptop_form, textvariable=self.laptop_name_var, width=22).grid(row=0, column=3, padx=(5, 12))
        ttk.Label(laptop_form, text="Team").grid(row=0, column=4, sticky="w")
        self.laptop_team_box = ttk.Combobox(laptop_form, textvariable=self.laptop_team_var, state="readonly", width=21)
        self.laptop_team_box.grid(row=0, column=5, padx=(5, 8))
        ttk.Button(laptop_form, text="Add laptop", command=self._add_laptop).grid(row=0, column=6, padx=3)
        ttk.Button(laptop_form, text="Assign selected laptop", command=self._assign_laptop).grid(row=1, column=1, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Button(laptop_form, text="Delete selected laptop", command=self._delete_laptop).grid(row=1, column=4, columnspan=2, sticky="w", pady=(8, 0))
        self.laptops_tree.bind("<<TreeviewSelect>>", self._on_laptop_selected)

    def _build_members_tab(self) -> None:
        tab = self.members_tab
        form = ttk.LabelFrame(tab, text="Register or update a member", padding=10)
        form.pack(fill="x", pady=(0, 10))
        self.member_id_var = tk.StringVar()
        self.member_name_var = tk.StringVar()
        self.member_team_var = tk.StringVar()
        self.member_uid_var = tk.StringVar()

        fields = ttk.Frame(form)
        fields.pack(fill="x")
        ttk.Label(fields, text="Member ID").grid(row=0, column=0, sticky="w")
        ttk.Entry(fields, textvariable=self.member_id_var, width=17).grid(row=1, column=0, padx=(0, 12), pady=(3, 8), sticky="w")
        ttk.Label(fields, text="Member name").grid(row=0, column=1, sticky="w")
        ttk.Entry(fields, textvariable=self.member_name_var, width=25).grid(row=1, column=1, padx=(0, 12), pady=(3, 8), sticky="w")
        ttk.Label(fields, text="Team").grid(row=0, column=2, sticky="w")
        self.member_team_box = ttk.Combobox(fields, textvariable=self.member_team_var, state="readonly", width=23)
        self.member_team_box.grid(row=1, column=2, padx=(0, 12), pady=(3, 8), sticky="w")
        ttk.Label(fields, text="NFC card UID (optional)").grid(row=0, column=3, sticky="w")
        ttk.Entry(fields, textvariable=self.member_uid_var, width=22).grid(row=1, column=3, pady=(3, 8), sticky="w")

        buttons = ttk.Frame(form)
        buttons.pack(fill="x")
        ttk.Button(buttons, text="Add / Save member", command=self._save_member).pack(side="left")
        ttk.Button(buttons, text="Clear form", command=self._clear_member_form).pack(side="left", padx=7)
        ttk.Button(buttons, text="Activate card", command=lambda: self._set_member_active(True)).pack(side="left", padx=(18, 5))
        ttk.Button(buttons, text="Deactivate card", command=lambda: self._set_member_active(False)).pack(side="left", padx=5)
        ttk.Button(buttons, text="Delete member", command=self._delete_member).pack(side="right")

        members_box = ttk.LabelFrame(tab, text="Registered members", padding=9)
        members_box.pack(fill="both", expand=True)
        columns = ("member_id", "member_name", "team_name", "card_uid", "status")
        self.members_tree = ttk.Treeview(members_box, columns=columns, show="headings", height=13)
        for key, label, width in [
            ("member_id", "Member ID", 110), ("member_name", "Member name", 190),
            ("team_name", "Team", 130), ("card_uid", "NFC card UID", 160),
            ("status", "Card access", 110),
        ]:
            self.members_tree.heading(key, text=label)
            self.members_tree.column(key, width=width, anchor="w")
        self.members_tree.pack(side="left", fill="both", expand=True)
        member_scroll = ttk.Scrollbar(members_box, orient="vertical", command=self.members_tree.yview)
        self.members_tree.configure(yscrollcommand=member_scroll.set)
        member_scroll.pack(side="right", fill="y")
        self.members_tree.bind("<<TreeviewSelect>>", self._on_member_selected)

    # ---------- Refresh helpers ----------

    def refresh_all(self) -> None:
        self._refresh_team_options()
        self._refresh_teams()
        self._refresh_laptops()
        self._refresh_members()

    def _refresh_team_options(self) -> None:
        teams = self.database.get_teams()
        self.team_labels = {f"{row['team_name']} ({row['team_id']})": row["team_id"] for row in teams}
        values = list(self.team_labels)
        if hasattr(self, "laptop_team_box"):
            self.laptop_team_box.configure(values=values)
            if self.laptop_team_var.get() not in values:
                self.laptop_team_var.set(values[0] if values else "")
        if hasattr(self, "member_team_box"):
            self.member_team_box.configure(values=values)
            if self.member_team_var.get() not in values:
                self.member_team_var.set(values[0] if values else "")

    def _refresh_teams(self) -> None:
        for item in self.teams_tree.get_children():
            self.teams_tree.delete(item)
        for team in self.database.list_team_summaries():
            self.teams_tree.insert("", "end", iid=team["team_id"], values=(
                team["team_id"], team["team_name"], team["member_count"], team["laptop_count"]
            ))

    def _refresh_laptops(self) -> None:
        for item in self.laptops_tree.get_children():
            self.laptops_tree.delete(item)
        for laptop in self.database.list_laptops_detailed():
            self.laptops_tree.insert("", "end", iid=laptop["laptop_id"], values=(
                laptop["laptop_id"], laptop["laptop_name"], laptop["team_id"], laptop["team_name"]
            ))

    def _refresh_members(self) -> None:
        for item in self.members_tree.get_children():
            self.members_tree.delete(item)
        for member in self.database.list_members():
            status = "ACTIVE" if member["active"] else ("NO CARD" if not member["card_uid"] else "INACTIVE")
            self.members_tree.insert("", "end", iid=member["member_id"], values=(
                member["member_id"], member["member_name"], member["team_name"],
                member["card_uid"] or "—", status,
            ))

    def _refresh_after_change(self, message: str) -> None:
        self.refresh_all()
        self.on_data_changed()
        self.status_var.set(message)

    def _selected_team_id(self) -> str | None:
        selected = self.laptop_team_var.get()
        return self.team_labels.get(selected)

    def _selected_member_team_id(self) -> str | None:
        selected = self.member_team_var.get()
        return self.team_labels.get(selected)

    # ---------- Team handlers ----------

    def _add_team(self) -> None:
        try:
            self.database.add_team(self.team_id_var.get(), self.team_name_var.get())
            self.team_id_var.set("")
            self.team_name_var.set("")
            self._refresh_after_change("Team created successfully.")
        except ValueError as exc:
            messagebox.showerror("Cannot add team", str(exc), parent=self.window)

    def _on_team_selected(self, _event=None) -> None:
        selection = self.teams_tree.selection()
        if not selection:
            return
        values = self.teams_tree.item(selection[0], "values")
        if values:
            self.team_id_var.set(values[0])
            self.team_name_var.set(values[1])

    def _update_team(self) -> None:
        selection = self.teams_tree.selection()
        if not selection:
            messagebox.showinfo("Select a team", "Select a team row first.", parent=self.window)
            return
        try:
            self.database.update_team(selection[0], self.team_name_var.get())
            self._refresh_after_change("Team name updated.")
        except ValueError as exc:
            messagebox.showerror("Cannot update team", str(exc), parent=self.window)

    def _delete_team(self) -> None:
        selection = self.teams_tree.selection()
        if not selection:
            messagebox.showinfo("Select a team", "Select a team row first.", parent=self.window)
            return
        team_id = selection[0]
        if not messagebox.askyesno("Delete team", f"Delete team {team_id}? Teams with assigned laptops or members cannot be deleted.", parent=self.window):
            return
        try:
            self.database.delete_team(team_id)
            self._refresh_after_change("Team deleted.")
        except ValueError as exc:
            messagebox.showerror("Cannot delete team", str(exc), parent=self.window)

    # ---------- Laptop handlers ----------

    def _on_laptop_selected(self, _event=None) -> None:
        selection = self.laptops_tree.selection()
        if not selection:
            self.laptop_selection = None
            return
        self.laptop_selection = selection[0]
        values = self.laptops_tree.item(self.laptop_selection, "values")
        if len(values) >= 3:
            label = next((key for key, value in self.team_labels.items() if value == values[2]), "")
            self.laptop_team_var.set(label)

    def _add_laptop(self) -> None:
        team_id = self._selected_team_id()
        try:
            self.database.add_laptop(self.laptop_id_var.get(), self.laptop_name_var.get(), team_id or "")
            self.laptop_id_var.set("")
            self.laptop_name_var.set("")
            self._refresh_after_change("Laptop added and assigned to its team.")
        except ValueError as exc:
            messagebox.showerror("Cannot add laptop", str(exc), parent=self.window)

    def _assign_laptop(self) -> None:
        if not self.laptop_selection:
            messagebox.showinfo("Select a laptop", "Select a laptop row first.", parent=self.window)
            return
        team_id = self._selected_team_id()
        if not team_id:
            messagebox.showinfo("Select a team", "Create or select a team first.", parent=self.window)
            return
        try:
            self.database.assign_laptop(self.laptop_selection, team_id)
            self._refresh_after_change("Laptop assignment updated.")
        except ValueError as exc:
            messagebox.showerror("Cannot assign laptop", str(exc), parent=self.window)

    def _delete_laptop(self) -> None:
        if not self.laptop_selection:
            messagebox.showinfo("Select a laptop", "Select a laptop row first.", parent=self.window)
            return
        if not messagebox.askyesno("Delete laptop", f"Delete {self.laptop_selection}?", parent=self.window):
            return
        try:
            self.database.delete_laptop(self.laptop_selection)
            self.laptop_selection = None
            self._refresh_after_change("Laptop deleted.")
        except ValueError as exc:
            messagebox.showerror("Cannot delete laptop", str(exc), parent=self.window)

    # ---------- Member handlers ----------

    def _save_member(self) -> None:
        team_id = self._selected_member_team_id()
        try:
            self.database.save_member(
                self.member_id_var.get(), self.member_name_var.get(),
                team_id or "", self.member_uid_var.get(),
            )
            self._refresh_after_change("Member information and NFC card assignment saved.")
            self._clear_member_form()
        except ValueError as exc:
            messagebox.showerror("Cannot save member", str(exc), parent=self.window)

    def _on_member_selected(self, _event=None) -> None:
        selection = self.members_tree.selection()
        if not selection:
            self.member_selection = None
            return
        self.member_selection = selection[0]
        rows = self.database.list_members()
        member = next((row for row in rows if row["member_id"] == self.member_selection), None)
        if not member:
            return
        self.member_id_var.set(member["member_id"])
        self.member_name_var.set(member["member_name"])
        team_label = next((key for key, value in self.team_labels.items() if value == member["team_id"]), "")
        self.member_team_var.set(team_label)
        self.member_uid_var.set(member["card_uid"] or "")

    def _clear_member_form(self) -> None:
        self.member_selection = None
        self.member_id_var.set("")
        self.member_name_var.set("")
        self.member_uid_var.set("")
        if self.member_team_box["values"]:
            self.member_team_var.set(self.member_team_box["values"][0])
        for item in self.members_tree.selection():
            self.members_tree.selection_remove(item)

    def _set_member_active(self, active: bool) -> None:
        member_id = self.member_selection or self.member_id_var.get().strip().upper()
        if not member_id:
            messagebox.showinfo("Select a member", "Select a member row first.", parent=self.window)
            return
        try:
            self.database.set_member_active(member_id, active)
            self._refresh_after_change("Card access activated." if active else "Card access deactivated.")
        except ValueError as exc:
            messagebox.showerror("Cannot change card access", str(exc), parent=self.window)

    def _delete_member(self) -> None:
        member_id = self.member_selection or self.member_id_var.get().strip().upper()
        if not member_id:
            messagebox.showinfo("Select a member", "Select a member row first.", parent=self.window)
            return
        if not messagebox.askyesno("Delete member", f"Delete member {member_id} and their NFC card assignment?", parent=self.window):
            return
        try:
            self.database.delete_member(member_id)
            self._refresh_after_change("Member and NFC card assignment deleted.")
            self._clear_member_form()
        except ValueError as exc:
            messagebox.showerror("Cannot delete member", str(exc), parent=self.window)
