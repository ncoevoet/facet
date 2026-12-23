"""The composition patterns SAMP-Net pools over, in the order of its checkpoint.

Kept out of ``models/samp_net.py`` (which imports torch at module scope) so
read-only CLI paths such as ``--list-models`` can report the pattern count
without pulling in the ML stack.
"""

COMPOSITION_PATTERNS = [
    'top_bottom',       # upper and lower half
    'left_right',       # left and right half
    'diagonal_down',    # the two triangles beside the line from top left to bottom right
    'diagonal_up',      # the two triangles beside the line from bottom left to top right
    'surround',         # centre and what is around it
    'quarter',          # 2x2 grid
    'cross',            # the four triangles between both diagonals
    'rule_of_thirds',   # 3x3 grid
]
