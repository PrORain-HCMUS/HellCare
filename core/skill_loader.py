"""
core/skill_loader.py — Dynamic skill loader for agent skills.
Loads skills from SKILL.md files with YAML frontmatter.
"""
from __future__ import annotations
import re
from pathlib import Path
from typing import Optional
import yaml


class Skill:
    """Represents a loaded agent skill."""
    
    def __init__(
        self,
        name: str,
        version: str,
        description: str,
        instructions: str,
        author: str = "",
        created: str = "",
        tools: list[str] = None,
        metadata: dict = None,
    ):
        self.name = name
        self.version = version
        self.description = description
        self.instructions = instructions
        self.author = author
        self.created = created
        self.tools = tools or []
        self.metadata = metadata or {}
    
    def __repr__(self):
        return f"<Skill {self.name} v{self.version}>"
    
    def get_system_prompt(self) -> str:
        """Get the full system prompt (instructions) for this skill."""
        return self.instructions


class SkillLoader:
    """Loads and manages agent skills from the skills directory."""
    
    def __init__(self, skills_dir: Path | str = None):
        if skills_dir is None:
            skills_dir = Path(__file__).parent.parent / "skills"
        self.skills_dir = Path(skills_dir)
        self._skills_cache: dict[str, Skill] = {}
    
    def load_skill(self, skill_name: str) -> Optional[Skill]:
        """
        Load a skill by name from its SKILL.md file.
        
        Args:
            skill_name: Name of the skill (e.g., "router-skill", "emergency-skill")
        
        Returns:
            Skill object or None if not found
        """
        # Check cache first
        if skill_name in self._skills_cache:
            return self._skills_cache[skill_name]
        
        # Try to find skill directory
        skill_dir = self.skills_dir / f"{skill_name.replace('-', '_')}_skill"
        if not skill_dir.exists():
            skill_dir = self.skills_dir / skill_name.replace("-", "_")
        
        if not skill_dir.exists():
            return None
        
        skill_file = skill_dir / "SKILL.md"
        if not skill_file.exists():
            return None
        
        # Load and parse SKILL.md
        try:
            content = skill_file.read_text(encoding="utf-8")
            skill = self._parse_skill_file(content, skill_name)
            
            # Cache the skill
            if skill:
                self._skills_cache[skill_name] = skill
            
            return skill
        
        except Exception as e:
            print(f"Error loading skill {skill_name}: {e}")
            return None
    
    def _parse_skill_file(self, content: str, skill_name: str) -> Optional[Skill]:
        """
        Parse a SKILL.md file with YAML frontmatter.
        
        Format:
        ---
        name: skill-name
        version: 1.0.0
        description: ...
        ---
        # Skill Instructions
        ...
        """
        # Extract YAML frontmatter
        frontmatter_pattern = r'^---\s*\n(.*?)\n---\s*\n(.*)$'
        match = re.match(frontmatter_pattern, content, re.DOTALL)
        
        if not match:
            # No frontmatter found
            return None
        
        frontmatter_text = match.group(1)
        instructions = match.group(2).strip()
        
        # Parse YAML
        try:
            frontmatter = yaml.safe_load(frontmatter_text)
        except yaml.YAMLError as e:
            print(f"YAML parsing error in {skill_name}: {e}")
            return None
        
        # Create Skill object
        return Skill(
            name=frontmatter.get("name", skill_name),
            version=frontmatter.get("version", "1.0.0"),
            description=frontmatter.get("description", ""),
            instructions=instructions,
            author=frontmatter.get("author", ""),
            created=frontmatter.get("created", ""),
            tools=frontmatter.get("tools", []),
            metadata=frontmatter,
        )
    
    def list_available_skills(self) -> list[str]:
        """List all available skills in the skills directory."""
        skills = []
        
        if not self.skills_dir.exists():
            return skills
        
        for item in self.skills_dir.iterdir():
            if item.is_dir() and (item / "SKILL.md").exists():
                # Extract skill name from directory name
                skill_name = item.name.replace("_skill", "").replace("_", "-")
                skills.append(skill_name)
        
        return sorted(skills)
    
    def reload_skill(self, skill_name: str) -> Optional[Skill]:
        """Reload a skill from disk, bypassing cache."""
        if skill_name in self._skills_cache:
            del self._skills_cache[skill_name]
        return self.load_skill(skill_name)
    
    def clear_cache(self):
        """Clear the skills cache."""
        self._skills_cache.clear()


# Singleton instance
_loader: SkillLoader | None = None

def get_skill_loader() -> SkillLoader:
    """Get the global skill loader instance."""
    global _loader
    if _loader is None:
        _loader = SkillLoader()
    return _loader


def load_skill(skill_name: str) -> Optional[Skill]:
    """Convenience function to load a skill."""
    return get_skill_loader().load_skill(skill_name)
