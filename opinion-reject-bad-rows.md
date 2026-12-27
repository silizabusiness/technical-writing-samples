# Reject Bad Rows. Do Not Quietly Repair Them.

A cleaning script can make a dataset look complete by filling gaps, correcting near-matches, and dropping rows that fail a check. The file that comes out is easier to load. It is also harder to trust, because the repairs are no longer visible.

The safer default is to separate three outcomes: rows that passed, rows that failed, and rows that were removed as duplicates. Each rejected row should carry the reason it failed. Each duplicate rule should be written down, because "same order" is a business decision, not a technical one.

This matters most when the cleaned file feeds a total. If invalid prices are replaced with zero, revenue falls and nobody sees why. If invalid dates are replaced with the export date, a monthly report moves orders into the wrong period. If duplicates are dropped without a count, two exports of the same purchase can either inflate the total or disappear without a trace.

A quality report does not need to be elaborate. Row counts are enough to start:

- how many rows arrived
- how many were accepted
- how many were rejected, and for which reasons
- how many duplicates were removed

If those numbers do not add back up to the input, the pipeline lost rows somewhere. That check is cheap, and it catches mistakes that a spot review of the clean file will miss.

There are cases where automatic correction is reasonable. Trimming spaces, lowercasing an email, and mapping `ES` to `Spain` are normalizations, not guesses. The line is crossed when the script invents a value the source did not contain, or chooses between two plausible interpretations without recording the choice.

Keep the raw file. Write the rejected rows beside the clean ones. Make the pipeline fail when a required column is missing. Those habits cost a little extra output, and they make the cleaned data explainable when someone asks why a number changed.
