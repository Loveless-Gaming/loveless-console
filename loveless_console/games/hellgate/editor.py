# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""The character editor pages (key E): pick a character, see its values, change some, confirm, write.

Everything about the save file itself is hgsave.py's job (our own module; its master copy and tests live outside the
console, see tests/test_hellgate_editor.py). These pages only show what it reads and pass on what the player asks for.
"""
import os

from . import hgsave

LABELS = (('palladium', 'Palladium'), ('stat_points', 'Stat points to spend'), ('skill_points', 'Skill points to spend'),
          ('accuracy', 'Accuracy'), ('strength', 'Strength'), ('stamina', 'Stamina'), ('willpower', 'Willpower'))
BACKUPS = 'before-edit'          # in save-backups, beside the save guard's own folders: the guard never prunes this one


def whole_number(text):
    """'50000', '50,000' and '50 000' -> 50000; anything else -> None."""
    digits = text.replace(',', '').replace(' ', '')
    return int(digits) if digits.isascii() and digits.isdigit() else None


def load_all(folder):
    """[(file name, path, HellgateSave or None, why it can't be read)] for every character in the folder."""
    rows = []
    for f in sorted(os.listdir(folder), key=str.lower) if os.path.isdir(folder) else []:
        if f.lower().endswith('.hg1'):
            path = os.path.join(folder, f)
            try:
                save = hgsave.HellgateSave.load(path)
                save.level, save.values()                    # what the pages show; a value it can't read refuses the save here
                rows.append((f, path, save, None))
            except hgsave.SaveError as e:
                rows.append((f, path, None, str(e)))
    return rows


class Editor:
    def __init__(self, ui, folder, backup_dir, is_running):
        self.ui = ui
        self.folder = folder
        self.backup_dir = backup_dir
        self.is_running = is_running

    def ask(self, prompt):
        return self.ui.keys.line('  ' + prompt).strip()

    def say(self, color, text):
        self.ui.wrap(text, 2, color)

    def closed(self):
        """True when the game is closed for certain; otherwise says why nothing can be changed now."""
        try:
            if not self.is_running():
                return True
            self.say('yel', 'Hellgate: London is running, so you can look but not change anything. Close the game first.')
        except hgsave.SaveError as e:
            self.say('yel', str(e))
        return False

    # ---- page 1: the characters
    def run(self):
        ui = self.ui
        ui.head('Edit a character')
        rows = load_all(self.folder)
        if not rows:
            ui.out('  no characters in %s' % self.folder)
            return
        for i, (f, _, save, why) in enumerate(rows, 1):
            if save:
                ui.out('  %2d  %-24s level %-3d %11s palladium' % (i, f[:-4][:24], save.level, format(save.values()['palladium'], ',')))
            else:
                ui.out(ui.c('dim', '   -  %-24s %s' % (f[:-4][:24], why)))
        if not any(save for _, _, save, _ in rows):
            return
        ans = self.ask('Which one? (number, Enter = none) ')
        if not ans:
            return
        n = whole_number(ans)
        if not n or n > len(rows) or not rows[n - 1][2]:
            self.say('yel', 'There is no character %s to edit.' % ans)
            return
        self.character(*rows[n - 1][:3])

    # ---- page 2: one character
    def character(self, f, path, save):
        ui = self.ui
        on_disk, before, limits = save.to_bytes(), save.values(), save.limits()
        can_write = self.closed()
        while True:
            now = save.values()
            changes = {k: now[k] for k, _ in LABELS if now[k] != before[k]}
            ui.head('%s, level %d' % (f[:-4], save.level))
            for i, (k, label) in enumerate(LABELS, 1):
                ok, why = save.can_set(k)
                value = format(before[k], ',') + (' -> ' + format(now[k], ',') if k in changes else '')
                note = '%s to %s' % tuple(format(x, ',') for x in limits[k]) if ok else why
                ui.out('  %d  %-22s %-24s ' % (i, label, value) + ui.c('dim', note))
            if not can_write:
                return
            ans = self.ask('Number to change%s, Enter = leave%s: ' % (
                (', w = write the changes', ' without writing') if changes else ('', ''))).lower()
            if not ans:
                if changes:
                    self.say('dim', 'Nothing was written.')
                return
            if ans == 'w' and changes:
                if self.write(f, path, on_disk, before, changes):
                    return
                continue
            n = whole_number(ans)
            if not n or n > len(LABELS):
                self.say('yel', 'Type a number from 1 to %d.' % len(LABELS))
                continue
            self.change(save, *LABELS[n - 1])

    def change(self, save, key, label):
        """Ask for one new value and set it in memory. The module decides what is allowed."""
        ok, why = save.can_set(key)
        if not ok:
            self.say('yel', why)
            return
        text = self.ask('%s, new value (Enter = keep): ' % label)
        if not text:
            return
        value = whole_number(text)
        if value is None:
            self.say('yel', 'That is not a whole number.')
            return
        try:
            save.set(key, value)
        except hgsave.SaveError as e:
            self.say('yel', str(e))

    # ---- page 3: confirm and write
    def write(self, f, path, on_disk, before, changes):
        """-> True when the page is done (written, or the save is no longer the one shown), False to go on editing."""
        ui = self.ui
        ui.head('Write these changes to %s?' % f)
        for k, label in LABELS:
            if k in changes:
                ui.out('  %-22s %s -> %s' % (label, format(before[k], ','), format(changes[k], ',')))
        self.say('dim', 'The save as it is now is copied first, to:')
        ui.out('    %s' % self.backup_dir)                      # paths on their own line: wrap() would break them
        if self.ask('Write them? (y/n) ').lower()[:1] != 'y':
            self.say('dim', 'Not written.')
            return False
        try:
            if hgsave.HellgateSave.load(path).to_bytes() != on_disk:
                self.say('yel', 'The save has changed since it was shown here. Nothing was written: press E to look again.')
                return True
            backup = hgsave.edit_file(path, changes, self.backup_dir, is_running=self.is_running)
        except hgsave.SaveError as e:
            self.say('red', str(e))
            return False
        self.say('grn', 'Written and read back. The save from before is:')
        ui.out('    %s' % backup)
        self.say('dim', 'To undo: close the game and copy that file over this one:')
        ui.out('    %s' % path)
        return True
