import React, { useEffect, useState } from "react";
import { useNavigate, useLocation } from "react-router-dom";
import { RadialProgress, SkillBar, ScoreBadge, Spinner } from "../components";
import { api } from "../auth";

export default function Results() {
  const nav = useNavigate();
  const loc = useLocation();
  const [aiText, setAiText]       = useState("");
  const [aiLoading, setAiLoading] = useState(false);
  const [aiShown, setAiShown]     = useState(false);

  const { result, role, skills } = loc.state || {};
  useEffect(() => { if (!result) nav("/assess"); }, []);
  if (!result) return null;

  const { score, gaps, strengths, label } = result;
  const scoreColor = score >= 75 ? "#43C6AC" : score >= 50 ? "#F7971E" : "#FF6584";
  const activeSkills = role
    ? Object.entries(role.skills).filter(([,v]) => v > 0)
    : [];

  const fetchAI = async () => {
    setAiShown(true);
    setAiLoading(true);
    try {
      const res = await api.post("/api/ai-insights", {
        target_role: role?.role_name,
        score,
        gaps:      gaps.slice(0, 5),
        strengths: strengths.slice(0, 4),
      });
      setAiText(res.data.text || "Could not generate insights.");
    } catch {
      setAiText(
        `1. Focus on "${gaps[0]?.skill || "your top gap"}" first — build a hands-on project that uses it directly.\n\n` +
        `2. Take a structured course on your top 2 gaps on Coursera or Udemy.\n\n` +
        `3. Showcase your strengths in a GitHub portfolio to make your existing skills visible to employers.`
      );
    } finally {
      setAiLoading(false);
    }
  };

  return (
    <div className="page">
      <div className="container">
        <div style={{display:"flex", gap:12, marginBottom:28, flexWrap:"wrap"}}>
          <button className="btn btn-secondary" style={{fontSize:13, padding:"8px 16px"}}
            onClick={() => nav("/assess")}>← New Assessment</button>
          <button className="btn btn-secondary" style={{fontSize:13, padding:"8px 16px"}}
            onClick={() => nav("/")}>🏠 Home</button>
          <button className="btn btn-ghost" style={{fontSize:13, padding:"8px 16px"}}
            onClick={() => nav("/history")}>📋 My History</button>
        </div>

        <h1 className="page-title" style={{fontSize:28}}>Your Results</h1>
        <p style={{color:"var(--sub)", marginBottom:28}}>
          Target: <strong style={{color:"var(--text)"}}>{role?.role_name}</strong>
        </p>

        {/* Score + breakdown */}
        <div className="grid-2" style={{marginBottom:24}}>
          <div className="card" style={{textAlign:"center", borderTop:`3px solid ${scoreColor}`}}>
            <div style={{fontSize:30, marginBottom:8}}>{role?.icon}</div>
            <div style={{fontSize:16, fontWeight:700, color:role?.color, marginBottom:24}}>
              {role?.role_name}
            </div>
            <RadialProgress value={score} color={scoreColor} size={160}/>
            <div style={{marginTop:20}}>
              <div style={{fontSize:20, fontWeight:800, color:scoreColor}}>{label}</div>
              <div style={{fontSize:12, color:"var(--sub)", marginTop:6}}>
                Cosine Similarity Score
              </div>
            </div>
            <div style={{display:"flex", gap:10, marginTop:20, justifyContent:"center"}}>
              <span className="tag" style={{background:"#43C6AC22",color:"#43C6AC"}}>
                {strengths.length} Strong
              </span>
              <span className="tag" style={{background:"#FF658422",color:"#FF6584"}}>
                {gaps.length} Gaps
              </span>
            </div>
          </div>

          <div className="card">
            <div className="section-title" style={{fontSize:15, marginBottom:20}}>
              Skill Breakdown
            </div>
            <div style={{maxHeight:420, overflowY:"auto", paddingRight:6}}>
              {activeSkills.map(([s, req]) => (
                <SkillBar key={s} skill={s} userLevel={skills?.[s] || 0} required={req}/>
              ))}
            </div>
          </div>
        </div>

        {/* Top Gaps */}
        {gaps.length > 0 && (
          <div className="card" style={{marginBottom:24}}>
            <div className="section-title" style={{fontSize:15, marginBottom:16}}>
              🎯 Priority Gaps
            </div>
            <div style={{display:"grid", gridTemplateColumns:"repeat(auto-fit,minmax(180px,1fr))", gap:14}}>
              {gaps.slice(0,6).map(g => (
                <div key={g.skill} style={{background:"#FF658411", border:"1px solid #FF658433",
                  borderRadius:10, padding:"14px 16px"}}>
                  <div style={{fontSize:14, fontWeight:700, color:"#FF6584"}}>{g.skill}</div>
                  <div style={{fontSize:12, color:"var(--sub)", marginTop:4}}>
                    You: {g.user_level} / Need: {g.required}
                  </div>
                  <div style={{fontSize:12, fontWeight:700, color:"#FF6584", marginTop:4}}>
                    +{g.deficit} levels
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Strengths */}
        {strengths.length > 0 && (
          <div className="card" style={{marginBottom:24}}>
            <div className="section-title" style={{fontSize:15, marginBottom:12}}>
              ✅ Your Strengths
            </div>
            <div style={{display:"flex", flexWrap:"wrap", gap:10}}>
              {strengths.map(s => (
                <span key={s.skill} className="tag"
                  style={{background:"#43C6AC22",color:"#43C6AC",padding:"6px 14px",fontSize:13}}>
                  {s.skill} ({s.user_level}/10)
                </span>
              ))}
            </div>
          </div>
        )}

        {/* AI Insights */}
        <div className="card">
          <div style={{display:"flex", alignItems:"center", justifyContent:"space-between",
            flexWrap:"wrap", gap:12, marginBottom: aiShown ? 20 : 0}}>
            <div>
              <div className="section-title" style={{fontSize:15, marginBottom:4}}>
                🤖 Claude AI Recommendations
              </div>
              {!aiShown && (
                <div style={{fontSize:13, color:"var(--sub)"}}>
                  Get personalised, actionable career guidance
                </div>
              )}
            </div>
            {!aiShown && (
              <button className="btn btn-primary" onClick={fetchAI}>
                ✨ Get AI Insights
              </button>
            )}
          </div>
          {aiShown && (
            aiLoading
              ? <div style={{textAlign:"center", padding:24}}><Spinner/></div>
              : <div style={{background:"var(--bg)", borderRadius:10, padding:20,
                  fontSize:14, lineHeight:1.9, color:"var(--text)", whiteSpace:"pre-wrap"}}>
                  {aiText}
                </div>
          )}
        </div>

        <div style={{display:"flex", gap:12, marginTop:24}}>
          <button className="btn btn-primary" style={{flex:1}}
            onClick={() => nav("/assess")}>🔄 New Assessment</button>
          <button className="btn btn-secondary" style={{flex:1}}
            onClick={() => nav("/")}>🏠 Home</button>
        </div>
      </div>
    </div>
  );
}
