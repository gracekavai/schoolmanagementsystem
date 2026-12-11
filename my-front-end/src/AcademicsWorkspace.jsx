import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import api from './api';
import './App.css';

function getRows(payload) {
  if (Array.isArray(payload)) return payload;
  if (Array.isArray(payload?.results)) return payload.results;
  if (Array.isArray(payload?.rows)) return payload.rows;
  return [];
}

function errorText(error) {
  const data = error.response?.data;
  if (typeof data?.detail === 'string') return data.detail;
  if (typeof data?.error === 'string') {
    const details = Array.isArray(data.errors) ? ` ${data.errors.join(' · ')}` : '';
    return `${data.error}${details}`;
  }
  if (data && typeof data === 'object') {
    const message = Object.entries(data).map(([field, messages]) => (
      `${field.replaceAll('_', ' ')}: ${Array.isArray(messages) ? messages.join(', ') : messages}`
    )).join(' · ');
    if (message) return message;
  }
  return error.message || 'Something went wrong. Please try again.';
}

function gradeNumber(value) {
  const match = String(value || '').match(/\d+/);
  return match ? match[0] : '';
}

function studentDisplayName(student) {
  return [student.first_name, student.middle_name, student.last_name].filter(Boolean).join(' ');
}

function csvCell(value) {
  return `"${String(value ?? '').replaceAll('"', '""')}"`;
}

function rankAssessmentMarks(marks) {
  let previousScore = null;
  let currentRank = 0;
  return [...marks]
    .filter((mark) => Number.isFinite(Number(mark.score)))
    .sort((first, second) => (
      Number(second.score) - Number(first.score)
      || (first.student_name || '').localeCompare(second.student_name || '')
      || (first.admission_number || '').localeCompare(second.admission_number || '')
    ))
    .map((mark, index) => {
      const score = Number(mark.score);
      if (score !== previousScore) currentRank = index + 1;
      previousScore = score;
      return { ...mark, rank: currentRank };
    });
}

function localDateValue() {
  const date = new Date();
  date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
  return date.toISOString().slice(0, 10);
}

function RecordTable({ rows, columns, emptyMessage }) {
  if (!rows.length) return <div className="workspace-empty">{emptyMessage}</div>;
  return (
    <div className="workspace-table-wrap" role="region" aria-label="Academic records" tabIndex="0">
      <table className="workspace-table">
        <thead><tr>{columns.map(([key, title]) => <th key={key} scope="col">{title}</th>)}</tr></thead>
        <tbody>{rows.map((row, index) => <tr key={row.id ?? index}>{columns.map(([key]) => <td key={key}>{row[key] ?? '—'}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

export default function AcademicsWorkspace() {
  const [profile, setProfile] = useState(null);
  const [assessments, setAssessments] = useState([]);
  const [terms, setTerms] = useState([]);
  const [gradeSubjects, setGradeSubjects] = useState([]);
  const [assessmentTypes, setAssessmentTypes] = useState([]);
  const [students, setStudents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [editingAssessment, setEditingAssessment] = useState(null);
  const [marks, setMarks] = useState({});
  const [attendanceDate, setAttendanceDate] = useState(localDateValue);
  const [attendanceClassId, setAttendanceClassId] = useState('');
  const [attendanceRows, setAttendanceRows] = useState([]);
  const [attendanceFile, setAttendanceFile] = useState(null);
  const [attendanceLoading, setAttendanceLoading] = useState(false);
  const [resultsTermId, setResultsTermId] = useState('');
  const [resultsGradeId, setResultsGradeId] = useState('');
  const [classResults, setClassResults] = useState(null);
  const [classResultsFile, setClassResultsFile] = useState(null);
  const [resultsLoading, setResultsLoading] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const loadWorkspace = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const endpoints = [
        '/auth/me/',
        '/academics/assessments/',
        '/academics/terms/',
        '/academics/grade-subjects/',
        '/academics/assessment-types/',
        '/students/',
      ];
      const responses = await Promise.all(endpoints.map((endpoint) => api.get(endpoint)));
      const currentProfile = responses[0].data;
      const loadedTerms = getRows(responses[2].data);
      const loadedGradeSubjects = getRows(responses[3].data);
      const role = String(currentProfile.role || '').trim().toUpperCase();
      if (!currentProfile.is_superuser && !['TEACHER', 'ACADEMIC_OFFICER', 'PRINCIPAL', 'SCHOOL_ADMIN'].includes(role)) {
        setProfile(currentProfile);
        setError('Your account does not have access to the academics workspace.');
        return;
      }
      setProfile(currentProfile);
      setAssessments(getRows(responses[1].data));
      setTerms(loadedTerms);
      setGradeSubjects(loadedGradeSubjects);
      setAssessmentTypes(getRows(responses[4].data));
      setStudents(getRows(responses[5].data));
      setResultsTermId((current) => current || String(loadedTerms[0]?.id || ''));
      setResultsGradeId((current) => current || String(loadedGradeSubjects[0]?.grade || ''));
    } catch (requestError) {
      console.error('Failed to load academics workspace.', requestError);
      setError(errorText(requestError));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  const role = profile?.role;
  const isAllowed = profile?.is_superuser === true
    || ['TEACHER', 'ACADEMIC_OFFICER', 'PRINCIPAL', 'SCHOOL_ADMIN'].includes(role);
  const activeAssessments = useMemo(() => assessments.filter((assessment) => assessment.status !== 'PUBLISHED'), [assessments]);
  const publishedAssessments = useMemo(() => assessments.filter((assessment) => assessment.status === 'PUBLISHED'), [assessments]);
  const resultsGrades = useMemo(() => {
    const grades = new Map();
    gradeSubjects.forEach((item) => {
      grades.set(String(item.grade), { id: String(item.grade), name: item.grade_name });
    });
    return [...grades.values()].sort((first, second) => first.name.localeCompare(second.name));
  }, [gradeSubjects]);
  const selectedResultsGrade = resultsGrades.find((item) => item.id === resultsGradeId);
  const subjectsForResultsGrade = useMemo(
    () => gradeSubjects.filter((item) => String(item.grade) === resultsGradeId),
    [gradeSubjects, resultsGradeId],
  );
  const studentsForResultsGrade = useMemo(() => {
    const selectedGradeNumber = gradeNumber(selectedResultsGrade?.name);
    if (!selectedGradeNumber) return [];
    return students
      .filter((student) => (
        student.is_active
        && gradeNumber(student.school_class_name || student.school_class?.grade) === selectedGradeNumber
      ))
      .sort((first, second) => first.admission_number.localeCompare(second.admission_number));
  }, [selectedResultsGrade, students]);
  const classResultsTemplate = useMemo(() => {
    if (!subjectsForResultsGrade.length || !studentsForResultsGrade.length) return '';
    const headers = ['admission_number', 'student_name', 'stream'];
    subjectsForResultsGrade.forEach((subject) => {
      ['MID', 'END', ...(subject.allows_project ? ['PROJ'] : [])].forEach((code) => {
        headers.push(`${subject.subject_code}_${code}`);
      });
    });
    const rows = studentsForResultsGrade.map((student) => [
      student.admission_number,
      [student.first_name, student.middle_name, student.last_name].filter(Boolean).join(' '),
      (student.school_class_name || '').replace(/^Grade\s*\d+\s*/i, ''),
    ]);
    return [
      headers.map(csvCell).join(','),
      ...rows.map((row) => row.concat(Array(headers.length - row.length).fill('')).map(csvCell).join(',')),
    ].join('\r\n');
  }, [subjectsForResultsGrade, studentsForResultsGrade]);
  const attendanceClasses = useMemo(() => {
    const classes = new Map();
    students.filter((student) => student.is_active).forEach((student) => {
      if (student.school_class) {
        classes.set(String(student.school_class), {
          id: String(student.school_class),
          name: student.school_class_name || `Class ${student.school_class}`,
        });
      }
    });
    return [...classes.values()].sort((first, second) => first.name.localeCompare(second.name));
  }, [students]);

  useEffect(() => {
    if (!attendanceClassId && attendanceClasses.length) {
      setAttendanceClassId(attendanceClasses[0].id);
    }
  }, [attendanceClassId, attendanceClasses]);

  const loadAttendance = useCallback(async () => {
    if (!attendanceClassId) {
      setAttendanceRows([]);
      return;
    }
    setAttendanceLoading(true);
    try {
      const response = await api.get(
        `/academics/attendance/?attendance_date=${encodeURIComponent(attendanceDate)}&school_class_id=${encodeURIComponent(attendanceClassId)}`
      );
      const records = getRows(response.data);
      const recordsByStudent = new Map(records.map((record) => [String(record.student), record]));
      const roster = students.filter((student) => (
        student.is_active && String(student.school_class) === attendanceClassId
      ));
      setAttendanceRows(roster.map((student) => {
        const record = recordsByStudent.get(String(student.id));
        return {
          student_id: student.id,
          admission_number: student.admission_number,
          name: [student.first_name, student.middle_name, student.last_name].filter(Boolean).join(' '),
          status: record?.status || '',
          remarks: record?.remarks || '',
        };
      }));
    } catch (requestError) {
      console.error('Failed to load attendance.', requestError);
      setError(errorText(requestError));
    } finally {
      setAttendanceLoading(false);
    }
  }, [attendanceClassId, attendanceDate, students]);

  useEffect(() => {
    if (attendanceClassId) void loadAttendance();
  }, [attendanceClassId, loadAttendance]);

  const createAssessment = async (event) => {
    event.preventDefault();
    setSubmitting(true);
    setError('');
    setNotice('');
    const values = Object.fromEntries(new FormData(event.currentTarget).entries());
    const payload = {
      academic_term: Number(values.academic_term),
      grade_subject: Number(values.grade_subject),
      assessment_type: Number(values.assessment_type),
      max_score: values.max_score,
    };
    try {
      await api.post('/academics/assessments/', payload);
      setNotice('Assessment created and saved as a draft.');
      setShowCreateForm(false);
      await loadWorkspace();
    } catch (requestError) {
      console.error('Failed to create assessment.', requestError);
      setError(errorText(requestError));
    } finally {
      setSubmitting(false);
    }
  };

  const saveMarks = async (event, assessment) => {
    event.preventDefault();
    const payload = Object.entries(marks)
      .filter(([, score]) => score !== '')
      .map(([studentId, score]) => ({ student_id: Number(studentId), score }));
    if (!payload.length) {
      setError('Enter at least one student score before saving.');
      return;
    }
    setSubmitting(true);
    setError('');
    setNotice('');
    try {
      const response = await api.post(`/academics/assessments/${assessment.id}/enter_marks/`, { marks: payload });
      setNotice(response.data.message || 'Marks saved successfully.');
      setEditingAssessment(null);
      setMarks({});
      await loadWorkspace();
    } catch (requestError) {
      console.error('Failed to save assessment marks.', requestError);
      setError(errorText(requestError));
    } finally {
      setSubmitting(false);
    }
  };

  const uploadMarksCSV = async (event, assessment) => {
    event.preventDefault();
    const form = event.currentTarget;
    const formData = new FormData(form);
    if (!formData.get('file')) {
      setError('Choose a marks CSV file to upload.');
      return;
    }
    setSubmitting(true);
    setError('');
    setNotice('');
    try {
      const response = await api.post(
        `/academics/assessments/${assessment.id}/upload_marks/`,
        formData,
      );
      setNotice(response.data.message || 'Marks uploaded successfully.');
      form.reset();
      await loadWorkspace();
    } catch (requestError) {
      console.error('Failed to upload marks CSV.', requestError);
      setError(errorText(requestError));
    } finally {
      setSubmitting(false);
    }
  };

  const loadClassResults = async () => {
    if (!resultsTermId || !resultsGradeId) {
      setError('Select an academic term and grade to view results.');
      return;
    }
    setResultsLoading(true);
    setError('');
    try {
      const response = await api.get(
        `/academics/class-results/?academic_term_id=${encodeURIComponent(resultsTermId)}&grade_id=${encodeURIComponent(resultsGradeId)}`,
      );
      setClassResults(response.data);
    } catch (requestError) {
      console.error('Failed to load class results.', requestError);
      setError(errorText(requestError));
    } finally {
      setResultsLoading(false);
    }
  };

  const uploadClassResults = async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const formData = new FormData(form);
    if (!formData.get('file')) {
      setError('Choose a class results CSV file to upload.');
      return;
    }
    setSubmitting(true);
    setError('');
    setNotice('');
    try {
      const response = await api.post('/academics/class-results/', formData);
      setNotice(response.data.message || 'Class results uploaded successfully.');
      setClassResultsFile(null);
      form.reset();
      await loadWorkspace();
      await loadClassResults();
    } catch (requestError) {
      console.error('Failed to upload class results.', requestError);
      setError(errorText(requestError));
    } finally {
      setSubmitting(false);
    }
  };

  const updateAttendanceRow = (studentId, field, value) => {
    setAttendanceRows((rows) => rows.map((row) => (
      row.student_id === studentId ? { ...row, [field]: value } : row
    )));
  };

  const saveAttendance = async (event) => {
    event.preventDefault();
    if (!attendanceRows.length || attendanceRows.some((row) => !row.status)) {
      setError('Select an attendance status for every student before saving.');
      return;
    }
    setSubmitting(true);
    setError('');
    setNotice('');
    try {
      const response = await api.post('/academics/attendance/bulk_record/', {
        attendance_date: attendanceDate,
        school_class_id: Number(attendanceClassId),
        records: attendanceRows.map((row) => ({
          student_id: row.student_id,
          status: row.status,
          remarks: row.remarks,
        })),
      });
      setNotice(response.data.message || 'Attendance saved successfully.');
      await loadAttendance();
    } catch (requestError) {
      console.error('Failed to save attendance.', requestError);
      setError(errorText(requestError));
    } finally {
      setSubmitting(false);
    }
  };

  const uploadAttendanceCSV = async (event) => {
    event.preventDefault();
    if (!attendanceFile) {
      setError('Choose an attendance CSV file to upload.');
      return;
    }
    const formData = new FormData();
    formData.append('file', attendanceFile);
    formData.append('attendance_date', attendanceDate);
    formData.append('school_class_id', attendanceClassId);
    setSubmitting(true);
    setError('');
    setNotice('');
    try {
      const response = await api.post('/academics/attendance/upload_csv/', formData);
      setNotice(response.data.message || 'Attendance uploaded successfully.');
      setAttendanceFile(null);
      event.currentTarget.reset();
      await loadAttendance();
    } catch (requestError) {
      console.error('Failed to upload attendance CSV.', requestError);
      setError(errorText(requestError));
    } finally {
      setSubmitting(false);
    }
  };

  const runAssessmentAction = async (assessment, action, successMessage) => {
    setSubmitting(true);
    setError('');
    setNotice('');
    try {
      await api.post(`/academics/assessments/${assessment.id}/${action}/`, {});
      setNotice(successMessage);
      await loadWorkspace();
    } catch (requestError) {
      console.error(`Failed to ${action} assessment.`, requestError);
      setError(errorText(requestError));
    } finally {
      setSubmitting(false);
    }
  };

  const studentsForAssessment = (assessment) => {
    const gradeSubject = gradeSubjects.find((item) => item.id === assessment.grade_subject);
    if (!gradeSubject) return [];
    const wantedGrade = gradeNumber(gradeSubject.grade_name);
    return students
      .filter((student) => (
        student.is_active
        && gradeNumber(student.school_class_name || student.school_class?.grade) === wantedGrade
        && (
          gradeSubject.is_core
          || (student.subject_enrolment_ids || []).some(
            (gradeSubjectId) => String(gradeSubjectId) === String(assessment.grade_subject),
          )
        )
      ))
      .sort((first, second) => studentDisplayName(first).localeCompare(studentDisplayName(second)));
  };
  const requiredResultCodes = [...new Set(
    subjectsForResultsGrade.flatMap((subject) => (
      subject.allows_project ? ['MID', 'END', 'PROJ'] : ['MID', 'END']
    )),
  )];
  const availableAssessmentCodes = new Set(assessmentTypes.map((item) => item.code));
  const missingResultCodes = requiredResultCodes.filter((code) => !availableAssessmentCodes.has(code));
  const selectedResultsTerm = terms.find((item) => String(item.id) === resultsTermId);

  if (loading) {
    return <main className="staff-loading"><div className="staff-loading-card"><span className="staff-loading-mark">U</span><span className="staff-loading-spinner" /><strong>Preparing your academics workspace</strong><p>Loading assessments and student lists…</p></div></main>;
  }

  if (!isAllowed || error && !profile) {
    return <main className="staff-page"><header className="staff-header"><Link className="brand" to="/"><span className="brand-mark">U</span><span className="brand-copy"><strong>UMOJA</strong><span>SENIOR SCHOOL</span></span></Link></header><div className="workspace-access-error"><strong>{isAllowed ? 'Workspace unavailable' : 'Access not available'}</strong><p>{error || 'Your account does not have access to the academics workspace.'}</p><Link to="/">Return to portals</Link></div></main>;
  }

  return (
    <main className="workspace-page staff-page">
      <header className="staff-header">
        <Link className="brand" to="/" aria-label="Umoja Senior School home"><span className="brand-mark">U</span><span className="brand-copy"><strong>UMOJA</strong><span>SENIOR SCHOOL</span></span></Link>
        <div className="staff-account">
          <span className="staff-profile"><span className="staff-profile-avatar">{profile?.username?.slice(0, 1).toUpperCase() || 'U'}</span><span><strong>{profile?.username}</strong><small>{role?.replaceAll('_', ' ')}</small></span></span>
          <button type="button" onClick={async () => { try { await api.post('/auth/logout/'); window.location.assign('/'); } catch (logoutError) { setError(errorText(logoutError)); } }}>Sign out</button>
        </div>
      </header>

      <div className="workspace-layout">
        <aside className="workspace-sidebar">
          <p>ACADEMICS WORKSPACE</p>
          <nav aria-label="Academics workspace navigation">
            <a className="is-active" href="#assessments"><span>AS</span>Assessments<b aria-hidden="true">›</b></a>
            <a href="#class-results"><span>RS</span>Class results<b aria-hidden="true">›</b></a>
            <a href="#marks"><span>MK</span>Marks & results<b aria-hidden="true">›</b></a>
            <a href="#attendance"><span>AT</span>Attendance<b aria-hidden="true">›</b></a>
            <a href="#students"><span>ST</span>Students<b aria-hidden="true">›</b></a>
          </nav>
          <div className="workspace-sidebar-foot"><span /> Teaching & learning</div>
        </aside>

        <section className="workspace-main">
          <div className="workspace-welcome">
            <div><p className="finance-eyebrow"><span /> TEACHING & LEARNING</p><h1>Welcome, {profile?.username || 'Educator'}</h1><p>Plan assessments, record marks, and keep student progress moving forward.</p></div>
            <div className="workspace-date">{new Date().toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })}<span><i /> Academic workspace</span></div>
          </div>

          {(error || notice) && <div className={`workspace-alert${error ? ' is-error' : ''}`} role={error ? 'alert' : 'status'}>{error || notice}</div>}

          <div className="workspace-stat-grid workspace-academic-stats">
            <article><span className="workspace-stat-icon">AS</span><div><p>Assessments</p><strong>{assessments.length}</strong><small>Across all terms</small></div></article>
            <article><span className="workspace-stat-icon is-gold">DR</span><div><p>In progress</p><strong>{activeAssessments.filter((item) => item.status === 'DRAFT').length}</strong><small>Drafts and marks entry</small></div></article>
            <article><span className="workspace-stat-icon is-green">PB</span><div><p>Published</p><strong>{publishedAssessments.length}</strong><small>Visible to students</small></div></article>
          </div>

          <section className="workspace-panel" id="class-results">
            <div className="workspace-section-heading">
              <div><h2>Class results upload</h2><p>Upload a whole grade's results and view overall, subject, and Red/Blue stream rankings.</p></div>
            </div>
            {role === 'ACADEMIC_OFFICER' || profile?.is_superuser ? (
              <form className="workspace-form-card" onSubmit={(event) => void uploadClassResults(event)}>
                <div className="workspace-form-grid">
                  <label>Academic term
                    <select
                      name="academic_term_id"
                      value={resultsTermId}
                      onChange={(event) => {
                        setResultsTermId(event.target.value);
                        setClassResults(null);
                        setClassResultsFile(null);
                      }}
                      required
                    >
                      <option value="" disabled>Select term</option>
                      {terms.map((term) => (
                        <option key={term.id} value={term.id}>
                          {term.financial_year_name || `Financial year ${term.financial_year}`} · Term {term.term_number}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>Grade (includes all streams)
                    <select
                      name="grade_id"
                      value={resultsGradeId}
                      onChange={(event) => {
                        setResultsGradeId(event.target.value);
                        setClassResults(null);
                        setClassResultsFile(null);
                      }}
                      required
                    >
                      <option value="" disabled>Select grade</option>
                      {resultsGrades.map((grade) => (
                        <option key={grade.id} value={grade.id}>{grade.name}</option>
                      ))}
                    </select>
                  </label>
                  <div className="workspace-form-span">
                    <p className="workspace-form-help">
                      The CSV template includes every active student in this grade, including Red and Blue streams. Enter scores in the subject assessment columns; blank scores count as zero. Leave elective columns blank for students not enrolled in that subject. Existing assessment maximums are respected; newly created assessments use a maximum of 100.
                    </p>
                    {classResultsTemplate ? (
                      <a
                        className="workspace-text-button"
                        href={`data:text/csv;charset=utf-8,${encodeURIComponent(classResultsTemplate)}`}
                        download={`${selectedResultsGrade?.name.replaceAll(' ', '-') || 'class'}-results-template.csv`}
                      >
                        Download class results CSV template
                      </a>
                    ) : (
                      <p className="workspace-form-help">Select a grade with active students and configured subjects to create the template.</p>
                    )}
                  </div>
                  <label className="workspace-file-picker workspace-form-span">
                    Choose completed results CSV
                    <input
                      name="file"
                      type="file"
                      accept=".csv,text/csv"
                      required
                      onChange={(event) => setClassResultsFile(event.target.files?.[0] || null)}
                    />
                  </label>
                </div>
                {missingResultCodes.length > 0 && (
                  <p className="workspace-form-help">
                    Configure these assessment types before uploading: {missingResultCodes.join(', ')}.
                  </p>
                )}
                <div className="workspace-form-actions">
                  <button
                    type="submit"
                    className="workspace-primary-button"
                    disabled={submitting || !classResultsFile || !resultsTermId || !resultsGradeId || !classResultsTemplate || missingResultCodes.length > 0}
                  >
                    {submitting ? 'Uploading results…' : 'Upload class results'}
                  </button>
                </div>
              </form>
            ) : (
              <p className="workspace-form-help">Only an Academic Officer can upload class results. Other academic staff can view the generated rankings.</p>
            )}

            <div className="workspace-form-actions">
              <button
                type="button"
                className="workspace-secondary-button"
                onClick={() => void loadClassResults()}
                disabled={resultsLoading || !resultsTermId || !resultsGradeId}
              >
                {resultsLoading ? 'Loading rankings…' : 'View class rankings'}
              </button>
            </div>
            {classResults && (
              <div className="workspace-ranking">
                <div className="workspace-ranking-heading">
                  <strong>{classResults.grade} · {selectedResultsTerm?.financial_year_name || 'Academic year'} Term {selectedResultsTerm?.term_number}</strong>
                  <span>Total marks rank · average grade · subject ranks · Red/Blue stream ranks</span>
                </div>
                <p className="workspace-form-help">
                  Subject results use the configured midterm/endterm/project weights. Average grade is based on the student's average subject percentage and the school's grade scale.
                </p>
                <RecordTable
                  rows={classResults.results}
                  columns={[
                    ['overall_rank', 'Overall rank'],
                    ['student_name', 'Student'],
                    ['admission_number', 'Admission no.'],
                    ['stream', 'Stream'],
                    ['total_marks', 'Total marks'],
                    ['average_score', 'Average %'],
                    ['average_grade', 'Average grade'],
                    ['stream_rank', 'Red/Blue rank'],
                  ]}
                  emptyMessage="No class results are available for this grade and term yet."
                />
                {classResults.subject_rankings.map((subject) => (
                  <section className="workspace-ranking" key={subject.subject_code}>
                    <div className="workspace-ranking-heading">
                      <strong>{subject.subject_name} · subject ranking</strong>
                      <span>{subject.subject_code}</span>
                    </div>
                    <RecordTable
                      rows={subject.rows}
                      columns={[
                        ['rank', 'Rank'],
                        ['student_name', 'Student'],
                        ['admission_number', 'Admission no.'],
                        ['stream', 'Stream'],
                        ['score', 'Term score'],
                        ['grade', 'Grade'],
                      ]}
                      emptyMessage={`No results for ${subject.subject_name}.`}
                    />
                  </section>
                ))}
              </div>
            )}
          </section>

          <section className="workspace-panel" id="assessments">
            <div className="workspace-section-heading">
              <div><h2>Assessment register</h2><p>Create an assessment, then enter marks beside each enrolled student’s name. Student names come from active school records.</p></div>
              <button type="button" className="workspace-primary-button" onClick={() => { setShowCreateForm((open) => !open); setError(''); }}>+ Create assessment</button>
            </div>
            {showCreateForm && (
              <form className="workspace-form-card" onSubmit={createAssessment}>
                <div className="workspace-form-heading"><div><h2>New assessment</h2><p>Choose the academic term, class subject, and assessment type.</p></div><button type="button" aria-label="Close form" onClick={() => setShowCreateForm(false)}>×</button></div>
                <div className="workspace-form-grid">
                  <label>Academic term<select name="academic_term" required defaultValue=""><option value="" disabled>Select term</option>{terms.map((term) => <option key={term.id} value={term.id}>{term.financial_year_name || `Financial year ${term.financial_year}`} · Term {term.term_number}</option>)}</select></label>
                  <label>Grade and subject<select name="grade_subject" required defaultValue=""><option value="" disabled>Select subject</option>{gradeSubjects.map((subject) => <option key={subject.id} value={subject.id}>{subject.grade_name} · {subject.subject_name}{subject.is_core ? ' · Core' : ' · Elective'}</option>)}</select></label>
                  <label>Assessment type<select name="assessment_type" required defaultValue=""><option value="" disabled>Select type</option>{assessmentTypes.map((type) => <option key={type.id} value={type.id}>{type.name} ({type.code})</option>)}</select></label>
                  <label>Maximum score<input name="max_score" type="number" min="1" step="0.01" defaultValue="100" required /></label>
                </div>
                {(!terms.length || !gradeSubjects.length || !assessmentTypes.length) && <p className="workspace-form-help">Some academic setup lists are empty. Ask a school administrator to configure terms, subjects, and assessment types before creating an assessment.</p>}
                <div className="workspace-form-actions"><button type="button" className="workspace-secondary-button" onClick={() => setShowCreateForm(false)}>Cancel</button><button type="submit" className="workspace-primary-button" disabled={submitting || !terms.length || !gradeSubjects.length || !assessmentTypes.length}>{submitting ? 'Saving…' : 'Create draft'}</button></div>
              </form>
            )}

            {assessments.length ? (
              <div className="workspace-assessment-list">
                {assessments.map((assessment) => {
                  const gradeSubject = gradeSubjects.find((item) => item.id === assessment.grade_subject);
                  const subjectLabel = assessment.subject_name || gradeSubject?.subject_name || `Subject ${assessment.grade_subject}`;
                  const term = terms.find((item) => item.id === assessment.academic_term);
                  const isEditing = editingAssessment === assessment.id;
                  const rankedMarks = rankAssessmentMarks(assessment.marks || []);
                  return (
                    <article className="workspace-assessment-card" key={assessment.id}>
                      <div className="workspace-assessment-main">
                        <span className="workspace-assessment-icon">AS</span>
                        <div><h3>{subjectLabel}</h3><p>{assessment.assessment_type_name || assessmentTypes.find((item) => item.id === assessment.assessment_type)?.name || 'Assessment'} · {gradeSubject?.grade_name || 'Grade'} · {term ? `Term ${term.term_number}` : `Term ${assessment.academic_term}`}</p></div>
                        <span className={`workspace-status ${assessment.status.toLowerCase()}`}>{assessment.status}</span>
                      </div>
                      <div className="workspace-assessment-actions">
                        {assessment.status === 'DRAFT' && (
                          <button type="button" className="workspace-secondary-button" onClick={() => {
                            setEditingAssessment(isEditing ? null : assessment.id);
                            setMarks(isEditing ? {} : Object.fromEntries(
                              (assessment.marks || []).map((mark) => [mark.student, String(mark.score)])
                            ));
                            setError('');
                          }}>
                            {isEditing ? 'Close marks' : 'Enter marks'}
                          </button>
                        )}
                        
                        {assessment.status === 'DRAFT' && role === 'ACADEMIC_OFFICER' && <button type="button" className="workspace-primary-button" disabled={submitting} onClick={() => void runAssessmentAction(assessment, 'approve', 'Assessment approved and ready for principal publication.')}>Approve results</button>}
                        {assessment.status === 'APPROVED' && role === 'PRINCIPAL' && <button type="button" className="workspace-primary-button" disabled={submitting} onClick={() => void runAssessmentAction(assessment, 'publish', 'Results published to the student portal.')}>Publish results</button>}
                        {assessment.status === 'APPROVED' && role !== 'PRINCIPAL' && <span className="workspace-action-note">Awaiting principal publication</span>}
                      </div>
                      {assessment.status === 'DRAFT' && (
                        <form className="workspace-upload-form" onSubmit={(event) => void uploadMarksCSV(event, assessment)}>
                          <div className="workspace-upload-copy">
                            <strong>Upload marks from CSV</strong>
                            <small>Columns: admission_number, score. Scores must be between 0 and {assessment.max_score}.</small>
                            <a
                              href={`data:text/csv;charset=utf-8,${encodeURIComponent('admission_number,score\n')}`}
                              download="marks-upload-template.csv"
                            >
                              Download CSV template
                            </a>
                          </div>
                          <label className="workspace-file-picker">Choose CSV file<input name="file" type="file" accept=".csv,text/csv" required /></label>
                          <button type="submit" className="workspace-primary-button" disabled={submitting}>
                            {submitting ? 'Uploading…' : 'Upload marks'}
                          </button>
                        </form>
                      )}
                      {rankedMarks.length > 0 && (
                        <section className="workspace-ranking" aria-label={`${subjectLabel} assessment ranking`}>
                          <div className="workspace-ranking-heading">
                            <strong>Marks ranked: highest to lowest</strong>
                            <span>{rankedMarks.length} students marked</span>
                          </div>
                          <RecordTable
                            rows={rankedMarks}
                            columns={[
                              ['rank', 'Rank'],
                              ['student_name', 'Student'],
                              ['admission_number', 'Admission no.'],
                              ['score', 'Score'],
                            ]}
                            emptyMessage="No marks have been entered yet."
                          />
                        </section>
                      )}
                      {isEditing && (
                        <form className="workspace-marks-form" onSubmit={(event) => void saveMarks(event, assessment)}>
                          <div className="workspace-section-heading"><div><h3>Enter marks · {subjectLabel}</h3><p>Scores out of {assessment.max_score}. Leave blank for students not being updated.</p></div></div>
                          {studentsForAssessment(assessment).length ? (
                            <>
                              <p className="workspace-form-help">Enter a score next to each student. Leave a blank score for students whose marks you are not updating.</p>
                              <div className="workspace-marks-list">
                                {studentsForAssessment(assessment).map((student) => (
                                  <label key={student.id}><span><strong>{studentDisplayName(student)}</strong><small>{student.admission_number}</small></span><input aria-label={`Score for ${studentDisplayName(student)}`} type="number" min="0" max={assessment.max_score} step="0.01" value={marks[student.id] ?? ''} onChange={(event) => setMarks((current) => ({ ...current, [student.id]: event.target.value }))} placeholder="Score" /></label>
                                ))}
                              </div>
                              <div className="workspace-form-actions"><button type="button" className="workspace-secondary-button" onClick={() => setEditingAssessment(null)}>Cancel</button><button className="workspace-primary-button" type="submit" disabled={submitting}>{submitting ? 'Saving…' : 'Save marks'}</button></div>
                            </>
                          ) : <div className="workspace-empty">No students are listed for this grade yet.</div>}
                        </form>
                      )}
                    </article>
                  );
                })}
              </div>
            ) : <div className="workspace-empty">No assessments are configured yet. Create one to start recording student results.</div>}
          </section>

          <section className="workspace-panel" id="marks">
            <div className="workspace-section-heading"><div><h2>Published results</h2><p>These are the assessments currently available to students.</p></div></div>
            <RecordTable rows={publishedAssessments.map((item) => ({ ...item, subject: item.subject_name || `Subject ${item.grade_subject}`, assessment: item.assessment_type_name || item.assessment_type }))} columns={[['subject', 'Subject'], ['assessment', 'Assessment'], ['academic_term', 'Term ID'], ['max_score', 'Out of'], ['status', 'Status']]} emptyMessage="No results have been published yet." />
          </section>

          <section className="workspace-panel" id="attendance">
            <div className="workspace-section-heading">
              <div><h2>Daily attendance</h2><p>Record class attendance manually or upload a CSV for the selected date.</p></div>
            </div>
            <div className="workspace-form-grid workspace-attendance-filters">
              <label>Attendance date<input type="date" value={attendanceDate} onChange={(event) => setAttendanceDate(event.target.value)} required /></label>
              <label>Class
                <select value={attendanceClassId} onChange={(event) => setAttendanceClassId(event.target.value)} required>
                  <option value="" disabled>Select class</option>
                  {attendanceClasses.map((schoolClass) => (
                    <option key={schoolClass.id} value={schoolClass.id}>{schoolClass.name}</option>
                  ))}
                </select>
              </label>
            </div>
            {!attendanceClasses.length ? (
              <div className="workspace-empty">No active students are available for attendance.</div>
            ) : attendanceLoading ? (
              <div className="workspace-empty">Loading attendance register…</div>
            ) : attendanceRows.length ? (
              <>
                <form onSubmit={(event) => void saveAttendance(event)}>
                  <div className="workspace-table-wrap">
                    <table className="workspace-table">
                      <thead><tr><th>Student</th><th>Admission no.</th><th>Status</th><th>Remarks</th></tr></thead>
                      <tbody>
                        {attendanceRows.map((row) => (
                          <tr key={row.student_id}>
                            <td>{row.name}</td>
                            <td>{row.admission_number}</td>
                            <td>
                              <select
                                aria-label={`Attendance status for ${row.name}`}
                                value={row.status}
                                onChange={(event) => updateAttendanceRow(row.student_id, 'status', event.target.value)}
                                required
                              >
                                <option value="" disabled>Select status</option>
                                <option value="PRESENT">Present</option>
                                <option value="ABSENT">Absent</option>
                                <option value="LATE">Late</option>
                                <option value="EXCUSED">Excused</option>
                              </select>
                            </td>
                            <td>
                              <input
                                aria-label={`Remarks for ${row.name}`}
                                value={row.remarks}
                                maxLength={250}
                                onChange={(event) => updateAttendanceRow(row.student_id, 'remarks', event.target.value)}
                                placeholder="Optional"
                              />
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="workspace-form-actions">
                    <button className="workspace-primary-button" type="submit" disabled={submitting || attendanceLoading}>
                      {submitting ? 'Saving…' : 'Save attendance'}
                    </button>
                  </div>
                </form>
                <form className="workspace-upload-form" onSubmit={(event) => void uploadAttendanceCSV(event)}>
                  <div>
                    <strong>Upload attendance CSV</strong>
                    <small>Required columns: admission_number, status. Optional: remarks. Status: PRESENT, ABSENT, LATE, or EXCUSED.</small>
                  </div>
                  <input
                    type="file"
                    accept=".csv,text/csv"
                    onChange={(event) => setAttendanceFile(event.target.files?.[0] || null)}
                    required
                  />
                  <button type="submit" className="workspace-secondary-button" disabled={submitting || !attendanceFile}>
                    {submitting ? 'Uploading…' : 'Upload attendance'}
                  </button>
                </form>
              </>
            ) : (
              <div className="workspace-empty">No active students are listed for this class.</div>
            )}
          </section>

          <section className="workspace-panel" id="students">
            <div className="workspace-section-heading"><div><h2>Student directory</h2><p>{students.length} student records available for marks entry.</p></div></div>
            <RecordTable rows={students} columns={[['admission_number', 'Admission no.'], ['first_name', 'First name'], ['last_name', 'Last name'], ['school_class_name', 'Class'], ['is_active', 'Active']]} emptyMessage="No student records are available." />
          </section>
        </section>
      </div>
    </main>
  );
}
