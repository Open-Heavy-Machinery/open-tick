/* SPDX-License-Identifier: Apache-2.0 */
/**
 * @file trace.h
 * @brief CSV trace of a run, with columns registered by the application.
 *
 * One row per step, readable by any spreadsheet or by pandas. The
 * application declares its columns once, then writes each row value by
 * value, in column order:
 *
 *     static const OtkTraceColumn COLS[] = {
 *         { "t_s", OTK_COL_REAL, 3 },
 *         { "rpm", OTK_COL_REAL, 2 },
 *         { "state", OTK_COL_TEXT, 0 },
 *     };
 *     otk_trace_init(&tr, fp, COLS, 3);      // writes the header
 *     otk_trace_real(&tr, t_s);
 *     otk_trace_real(&tr, rpm);
 *     otk_trace_text(&tr, "RUNNING");
 *     otk_trace_end_row(&tr);
 *
 * A value of the wrong kind, a missing or extra column, or text that would
 * break the CSV (a comma, a quote, a line break) is an error. Errors are
 * sticky: the first one is kept, the writer keeps the file line-structured,
 * and otk_trace_ok() reports it. A trace that silently shifts its columns
 * would plot the wrong signal.
 *
 * The file belongs to the caller, who opens and closes it.
 */

#ifndef OPENTICK_TRACE_H
#define OPENTICK_TRACE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

/** @brief A column's kind: how its values are printed. */
typedef enum {
    OTK_COL_REAL = 0, /**< printed with a fixed number of decimals, like "%.2f" */
    OTK_COL_INT,      /**< signed integer, like "%d" */
    OTK_COL_UINT,     /**< unsigned integer, like "%u" */
    OTK_COL_TEXT      /**< text without commas, quotes or line breaks */
} OtkColumnKind;

/** @brief One column of a trace. */
typedef struct {
    const char *name;   /**< the header's name; no comma, quote or line break */
    OtkColumnKind kind; /**< its kind */
    int decimals; /**< OTK_COL_REAL only, 0..17 */
} OtkTraceColumn;

/**
 * @brief A trace being written. Set it up with otk_trace_init(), and read
 *        its state with otk_trace_ok() and otk_trace_error().
 */
typedef struct {
    FILE *fp;                   /**< the file written to */
    const OtkTraceColumn *cols; /**< the columns, as given to otk_trace_init() */
    size_t n_cols;              /**< number of columns */
    size_t col;      /**< next column in the current row */
    uint64_t rows;   /**< rows completed */
    bool error;          /**< an error happened; the first is kept */
    char error_msg[128]; /**< the first error, if @c error */
} OtkTrace;

/**
 * @brief Checks the columns and writes the header line.
 * @return false if a column is malformed (no name, a comma in it, an
 *         unknown kind, decimals out of range) or the header cannot be written
 */
bool otk_trace_init(OtkTrace *t, FILE *fp, const OtkTraceColumn *cols, size_t n_cols);

/** @name Values of the current row, in column order
 * A value of the wrong kind for its column is reported as an error, and so
 * is a value past the last column.
 * @{ */
void otk_trace_real(OtkTrace *t, double v);             /**< a value for an OTK_COL_REAL column, with its decimals */
void otk_trace_int(OtkTrace *t, long long v);           /**< a value for an OTK_COL_INT column */
void otk_trace_uint(OtkTrace *t, unsigned long long v); /**< a value for an OTK_COL_UINT column */
void otk_trace_text(OtkTrace *t, const char *s);        /**< a value for an OTK_COL_TEXT column; NULL, or a comma, quote or line break in it, is an error and leaves the cell empty */
void otk_trace_empty(OtkTrace *t); /**< a column with no value in this row (any kind) */
/** @} */

/**
 * @brief Ends the row. Missing columns are left empty and reported as an error.
 * @return otk_trace_ok()
 */
bool otk_trace_end_row(OtkTrace *t);

/** @brief False after the first error. */
bool otk_trace_ok(const OtkTrace *t);

/** @brief The first error, or "" if there is none. */
const char *otk_trace_error(const OtkTrace *t);

#endif /* OPENTICK_TRACE_H */
